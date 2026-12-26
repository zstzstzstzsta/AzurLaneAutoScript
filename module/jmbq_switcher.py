import os
import re
import tempfile
import time

from PIL import Image

from module.exception import GameStuckError
from module.logger import logger

PROFILE_NORMAL = 'normal'
PROFILE_PVP = 'pvp'

# (attack, defense, reload)
PROFILES = {
    PROFILE_NORMAL: (400, 1000, 400),
    PROFILE_PVP: (1, 1, 1),
}

# Landscape 1280x720 coordinates for JMBQ 3.4.0 floating menu
PLAN_COORDS = {
    PROFILE_NORMAL: (270, 18),  # 上路
    PROFILE_PVP: (325, 18),     # 中路
}
TAB_COMMON_COORD = (155, 78)    # 常用
TAB_OTHER_COORD = (270, 78)     # 其他
BTN_CLOSE_COORD = (360, 470)    # 关闭窗口
# Row 6 on 其他 tab (scrolled to top): 移除困难限制
OTHER_HARD_UNLOCK_Y = 343
OTHER_HARD_UNLOCK_Y_RANGE = (330, 358)
OTHER_HARD_UNLOCK_TAP = (355, 343)

# Multiplier label Y coordinates (for InputNum fallback) and SeekBar track Y bands
MULT_LABEL_YS = (128, 235, 342)
SEEKBAR_Y_BANDS = (
    range(168, 183),
    range(275, 290),
    range(382, 397),
)
INPUT_EDIT_COORD = (640, 355)
INPUT_OK_COORD = (805, 458)


class JmbqSwitcher:
    def __init__(self):
        self.last_pid = None
        self.current_profile = None

    @staticmethod
    def _adb_tap(device, x, y):
        device.adb_shell(['input', 'tap', str(int(x)), str(int(y))])

    @staticmethod
    def _get_game_pid(device):
        out = device.adb_shell(['pidof', device.package]).strip()
        return out.split()[0] if out else ''

    @staticmethod
    def _get_overlay_rect(device):
        """Return (x1, y1, x2, y2) of JMBQ overlay window, or None."""
        out = device.adb_shell(['dumpsys', 'window', 'windows'])
        blocks = out.split('Window #')
        for blk in blocks:
            if f'{device.package}/' not in blk:
                continue
            if 'ty=APPLICATION ' not in blk and 'ty=APPLICATION\r' not in blk and 'ty=APPLICATION\n' not in blk:
                continue
            m = re.search(r'mFrame=\[(\d+),(\d+)\]\[(\d+),(\d+)\]', blk)
            if m:
                return tuple(int(v) for v in m.groups())
        return None

    def _wait_overlay_rect(self, device, expanded=None, timeout=15.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            rect = self._get_overlay_rect(device)
            if rect is not None:
                w = rect[2] - rect[0]
                h = rect[3] - rect[1]
                if expanded is None:
                    return rect
                if expanded and w >= 200 and h >= 200:
                    return rect
                if not expanded and w < 120 and h < 120:
                    return rect
            time.sleep(0.4)
        return None

    @staticmethod
    def _grab_screen(device):
        remote = '/sdcard/jmbq_check.png'
        fd, local = tempfile.mkstemp(suffix='.png')
        os.close(fd)
        try:
            device.adb_shell(['screencap', '-p', remote])
            device.adb.sync.pull(remote, local)
            with Image.open(local) as img:
                return img.convert('RGB')
        finally:
            if os.path.exists(local):
                try:
                    os.remove(local)
                except OSError:
                    pass

    @staticmethod
    def _count_red(px, x1, x2, y1, y2):
        cnt = 0
        for x in range(x1, x2):
            for y in range(y1, y2):
                r, g, b = px[x, y]
                if r > 160 and g < 80 and b < 80:
                    cnt += 1
        return cnt

    @staticmethod
    def _count_green(px, x1, x2, y1, y2):
        cnt = 0
        for x in range(x1, x2):
            for y in range(y1, y2):
                r, g, b = px[x, y]
                if g > 160 and r < 100 and b < 100:
                    cnt += 1
        return cnt

    def _ensure_hard_unlock_on(self, device):
        """Ensure JMBQ 其他 -> 移除困难限制 is ON when running normal profile."""
        self._adb_tap(device, *TAB_OTHER_COORD)
        time.sleep(0.35)
        device.adb_shell(['input', 'swipe', '200', '160', '200', '380', '250'])
        time.sleep(0.35)
        y1, y2 = OTHER_HARD_UNLOCK_Y_RANGE
        for attempt in range(2):
            img = self._grab_screen(device)
            px = img.load()
            other_red = self._count_red(px, 240, 300, 60, 95)
            if other_red < 30:
                logger.warning(f'[JMBQ] 其他 tab not selected (other_red={other_red}), retrying tap')
                self._adb_tap(device, *TAB_OTHER_COORD)
                time.sleep(0.6)
                continue
            on_green = self._count_green(px, 355, 428, y1, y2)
            off_red = self._count_red(px, 280, 350, y1, y2)
            logger.info(f'[JMBQ] hard_unlock check: on_green={on_green}, off_red={off_red}')
            if on_green >= 80 and off_red < 30:
                logger.info('[JMBQ] Verified 移除困难限制 = ON')
                return True
            if off_red >= 80 and on_green < 30:
                logger.info('[JMBQ] Toggling 移除困难限制 ON')
                self._adb_tap(device, *OTHER_HARD_UNLOCK_TAP)
                time.sleep(0.5)
                continue
            logger.warning(f'[JMBQ] Unexpected 移除困难限制 pixels (green={on_green}, red={off_red}), leaving untouched')
            return False
        return False

    @staticmethod
    def _seekbars_active(px, x_pos=100):
        active = []
        for band in SEEKBAR_Y_BANDS:
            hit = False
            for y in band:
                r, g, b = px[x_pos, y]
                if g > 120 and b > 120 and r < 120:
                    hit = True
                    break
            active.append(hit)
        return active

    def _verify_menu_state(self, device, profile):
        img = self._grab_screen(device)
        px = img.load()
        up_red = self._count_red(px, 250, 295, 8, 35)
        mid_red = self._count_red(px, 305, 350, 8, 35)
        common_red = self._count_red(px, 115, 195, 60, 95)
        seekbars_65 = self._seekbars_active(px, x_pos=65)
        seekbars_100 = self._seekbars_active(px, x_pos=100)
        logger.info(
            f'[JMBQ] verify({profile}): up_red={up_red}, mid_red={mid_red}, '
            f'common_red={common_red}, sb65={seekbars_65}, sb100={seekbars_100}'
        )
        if common_red < 40:
            return False, 'common_tab_not_selected'
        if profile == PROFILE_PVP:
            ok = (mid_red >= 50) and (up_red < 15) and (not any(seekbars_65)) and (not any(seekbars_100))
            return ok, 'ok' if ok else 'pvp_state_mismatch'
        ok = (up_red >= 50) and (mid_red < 15) and all(seekbars_100)
        return ok, 'ok' if ok else 'normal_state_mismatch'

    def _input_multipliers(self, device, values):
        for y, val in zip(MULT_LABEL_YS, values):
            self._adb_tap(device, 80, y)
            time.sleep(0.7)
            self._adb_tap(device, *INPUT_EDIT_COORD)
            time.sleep(0.3)
            device.adb_shell(['input', 'text', str(val)])
            time.sleep(0.3)
            self._adb_tap(device, *INPUT_OK_COORD)
            time.sleep(0.7)

    def _open_menu(self, device):
        rect = self._wait_overlay_rect(device, timeout=15.0)
        if rect is None:
            return False
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        if w >= 200 and h >= 200:
            return True
        cx = (rect[0] + rect[2]) // 2
        cy = (rect[1] + rect[3]) // 2
        for _ in range(3):
            self._adb_tap(device, cx, cy)
            if self._wait_overlay_rect(device, expanded=True, timeout=2.5) is not None:
                return True
        return False

    def _close_menu(self, device):
        rect = self._get_overlay_rect(device)
        if rect is None:
            return True
        if (rect[2] - rect[0]) < 120 and (rect[3] - rect[1]) < 120:
            return True
        for _ in range(3):
            self._adb_tap(device, *BTN_CLOSE_COORD)
            if self._wait_overlay_rect(device, expanded=False, timeout=2.5) is not None:
                return True
        return False

    def ensure_profile(self, device, profile, force=False):
        pid = self._get_game_pid(device)
        if (
            not force
            and profile != PROFILE_PVP
            and self.current_profile == profile
            and pid
            and pid == self.last_pid
        ):
            return True

        logger.info(f'[JMBQ] Switching multipliers to `{profile}` {PROFILES[profile]} (pid={pid})')
        last_err = 'unknown'
        for _ in range(2):
            try:
                if not self._open_menu(device):
                    last_err = 'open_menu_failed'
                    continue

                self._adb_tap(device, *TAB_COMMON_COORD)
                time.sleep(0.35)
                device.adb_shell(['input', 'swipe', '200', '160', '200', '380', '250'])
                time.sleep(0.35)
                self._adb_tap(device, *PLAN_COORDS[profile])
                time.sleep(0.6)

                ok, reason = self._verify_menu_state(device, profile)
                if not ok and reason == 'common_tab_not_selected':
                    logger.warning('[JMBQ] Common tab not ready, waiting 1.5s and retrying')
                    time.sleep(1.5)
                    self._adb_tap(device, *TAB_COMMON_COORD)
                    time.sleep(0.35)
                    device.adb_shell(['input', 'swipe', '200', '160', '200', '380', '250'])
                    time.sleep(0.35)
                    self._adb_tap(device, *PLAN_COORDS[profile])
                    time.sleep(0.6)
                    ok, reason = self._verify_menu_state(device, profile)
                if not ok:
                    logger.warning(f'[JMBQ] Plan switch check failed ({reason}), applying exact values')
                    self._adb_tap(device, *TAB_COMMON_COORD)
                    time.sleep(0.3)
                    device.adb_shell(['input', 'swipe', '200', '160', '200', '380', '250'])
                    time.sleep(0.3)
                    self._adb_tap(device, *PLAN_COORDS[profile])
                    time.sleep(0.4)
                    self._input_multipliers(device, PROFILES[profile])
                    ok, reason = self._verify_menu_state(device, profile)

                if ok and profile == PROFILE_NORMAL:
                    self._ensure_hard_unlock_on(device)
                    self._adb_tap(device, *TAB_COMMON_COORD)
                    time.sleep(0.25)

                self._close_menu(device)
                if ok:
                    self.last_pid = self._get_game_pid(device) or pid
                    self.current_profile = profile
                    logger.info(f'[JMBQ] Confirmed `{profile}` {PROFILES[profile]}')
                    return True
                last_err = reason
            except Exception as e:
                last_err = repr(e)
                try:
                    self._close_menu(device)
                except Exception:
                    pass
            time.sleep(0.8)

        raise GameStuckError(f'Failed to switch JMBQ multipliers to `{profile}`: {last_err}')


if __name__ == '__main__':
    import sys
    from module.config.config import AzurLaneConfig
    from module.device.device import Device

    target = sys.argv[1] if len(sys.argv) > 1 else PROFILE_NORMAL
    if target not in PROFILES:
        print(f'Usage: python -m module.jmbq_switcher [{PROFILE_NORMAL}|{PROFILE_PVP}]')
        sys.exit(2)
    cfg = AzurLaneConfig('alas')
    dev = Device(cfg)
    switcher = JmbqSwitcher()
    switcher.ensure_profile(dev, target, force=True)
    print(f'SUCCESS: {target} {PROFILES[target]}')
