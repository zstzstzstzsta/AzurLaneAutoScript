from scipy import signal

from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import *
from module.exception import HardNotSatisfied
from module.handler.assets import *
from module.handler.info_handler import InfoHandler
from module.logger import logger
from module.map.assets import *
from module.map.fleet_bar import FleetBarDetector


class FleetOperator:
    FLEET_IN_USE_STD = 27  # In use 52, not in use (3, 6).

    OFFSET = (-20, -80, 20, 5)

    def __init__(self, choose, advice, bar, clear, in_use, hard_satisfied, main):
        """
        Args:
            choose (Button): Button to activate or deactivate dropdown menu.
            advice (Button): Button to recommend ships.
            bar (Button): Dropdown menu for fleet selection。
            clear (Button): Button to clear current fleet.
            in_use (Button): Button to detect if it's using current fleet.
            hard_satisfied (Button): Area to detect if fleet satiesfies hard restrictions.
            main (InfoHandler): Alas module.
        """
        self._choose = choose
        self._advice = advice
        self._bar = bar
        self._clear = clear
        self._in_use = in_use
        self._hard_satisfied = hard_satisfied
        self.main = main
        self.options = {}
        self.options_error = ''

        if main.appear(clear, offset=FleetOperator.OFFSET):
            choose.load_offset(clear)
            bar.load_offset(clear)
            in_use.load_offset(clear)
            hard_satisfied.load_offset(clear)

    def __str__(self):
        return str(self._choose)[:-7]

    def allow(self):
        """
        Returns:
            bool: If current fleet is allow to be chosen.
        """
        return self.main.appear(self._clear, offset=FleetOperator.OFFSET)

    def is_hard(self):
        """
        Returns:
            bool: Whether to have a recommend. If so, this stage is a hard campaign.
        """
        return self.main.appear(self._advice, offset=FleetOperator.OFFSET)

    def is_hard_satisfied(self):
        """
        Detect how many light orange lines are there.
        Having lines means current map has stat limits and user has satisfied at least one of them,
        so this is a hard map.

        Returns:
            bool: If current fleet satisfies hard restrictions.
                Or None if this is not a hard mode
        """
        if not self.is_hard():
            return None

        area = self._hard_satisfied.button
        image = color_similarity_2d(self.main.image_crop(area, copy=False), color=(249, 199, 0))
        height = cv2.reduce(image, 1, cv2.REDUCE_AVG).flatten()
        parameters = {'height': 180, 'distance': 5}
        peaks, _ = signal.find_peaks(height, **parameters)
        lines = len(peaks)
        # logger.attr('Light_orange_line', lines)
        return lines > 0

    def raise_hard_not_satisfied(self):
        if self.is_hard_satisfied() is False:
            stage = self.main.config.Campaign_Name
            logger.critical(f'Stage "{stage}" is a hard mode, '
                            f'please prepare your fleet "{str(self)}" in game before running Alas')
            raise HardNotSatisfied

    def clear(self):
        """
        Clear chosen fleet.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        for _ in main.loop():
            # Popups when clearing hard fleets
            if self.main.handle_popup_confirm(str(self._clear)):
                continue

            # check CLEAR button to avoid early stopped at popup showing animation
            if self.allow():
                # End
                if not self.in_use():
                    break

                # Click
                if click_timer.reached():
                    main.device.click(self._clear)
                    click_timer.reset()

    def recommend(self):
        """
        Recommend fleet
        """
        main = self.main
        click_timer = Timer(3, count=6)
        for _ in main.loop():
            # End
            if self.in_use():
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def update_options(self):
        det = FleetBarDetector(self.main, bar=self._bar, choose=self._choose)
        self.options, self.options_error = det.get_options()

    def open(self, skip_first_screenshot=True):
        """
        Activate dropdown menu for fleet selection.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        # TODO: Simplify if `for state in main.loop(): if state.first:` is available
        # TODO: Simplify if `@cached_on_screenshot` is available
        # TODO: write tests for FleetBarDetector

        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            # End
            if self.options:
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def close(self, skip_first_screenshot=True):
        """
        Deactivate dropdown menu for fleet selection.
        """
        main = self.main
        click_timer = Timer(3, count=6)
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            # End
            if not self.options:
                break

            # Click
            if click_timer.reached():
                main.device.click(self._choose)
                click_timer.reset()

    def click(self, index, skip_first_screenshot=True):
        """
        Choose a fleet on dropdown menu, and dropdown deactivated.

        Args:
            index (int): Fleet index, 1-6.
            skip_first_screenshot (bool):
        """
        main = self.main
        click_timer = Timer(3, count=6)
        infobar_ignore = Timer(1, count=2)
        while 1:
            if skip_first_screenshot:
                skip_first_screenshot = False
            else:
                main.device.screenshot()
                self.update_options()

            if not self.options:
                # End
                if self.in_use():
                    break
                else:
                    self.open()

            # half loaded infobar may cover one option
            # mute warnings within infobar_ignore, as infobar animation will end quickly
            if len(self.options) not in (2, 6):
                if infobar_ignore.started() and infobar_ignore.reached():
                    logger.warning(self.options_error)
                else:
                    infobar_ignore.start()
                    continue

            button = self.options.get(index)
            if button is None:
                if click_timer.reached():
                    logger.error(f'No fleet option {index} to select')
                    self.close()
                    break
                else:
                    # clicked just now, maybe click animation covers the option and dropdown menu didn't close that fast
                    continue
            if button.selected:
                logger.info(f'Fleet option {index} is already selected')
                self.close()
                break

            # Click
            if click_timer.reached():
                main.device.click(button)
                click_timer.reset()

    def in_use(self):
        """
        Returns:
            bool: If has selected to any fleet.
        """
        # Handle the info bar of auto search info.
        # if area_cross_area(self._in_use.area, INFO_BAR_1.area):
        #     self.main.handle_info_bar()

        # Cropping FLEET_*_IN_USE to avoid detecting info_bar, also do the trick.
        # It also avoids wasting time on handling the info_bar.
        image = self.main.image_crop(self._in_use.button, copy=False)

        # special fix for Perseus skin, which color is so flat
        # https://github.com/LmeSzinc/AzurLaneAutoScript/issues/5678
        # no ship is in color (71, 70, 63)
        color = cv2.mean(image)[:3]
        # Perseus skin
        if color_similar(color, (224, 154, 114), threshold=30):
            return True

        # Akane Shinjo skin: Room of Secrets
        # special fix for fleet card bottom area having a bluish background color
        if color_similar(color, (124, 141, 171), threshold=30):
            return True

        gray = rgb2gray(image)
        return np.std(gray.flatten(), ddof=1) > self.FLEET_IN_USE_STD

    def ensure_to_be(self, index):
        """
        Set to a specific fleet.

        Args:
            index (int): Fleet index, 1-6.
        """
        logger.info(f'Fleet {self} set to {index}')
        self.open()
        self.click(index)


class FleetPreparation(InfoHandler):
    map_fleet_checked = False
    map_is_hard_mode = False

    _TW_HARD_SLOT_XS = (433, 536, 638, 749, 851, 953)
    _TW_HARD_PICKER_CONFIRM = (1070, 675)
    _TW_HARD_FILTER_SORT_LEVEL = (438, 58)
    _TW_HARD_FILTER_RARITY_COMMON = (438, 450)
    _TW_HARD_FILTER_RARITY_ALL = (290, 450)

    def _tw_slot_occupied(self, img, x, yc):
        # Use upper half of slot to exclude bottom class badges
        patch = img[max(0, yc - 32):max(0, yc - 2), max(0, x - 28):x + 28]
        if patch.size == 0:
            return False
        top_mean = float(np.mean(patch))
        top_std = float(np.mean(np.std(patch, axis=(0, 1))))
        return top_mean > 100.0 and top_std > 30.0

    def _tw_hard_clear_fleet(self, fleet_op):
        main_occ, van_occ, _ = self._tw_hard_slot_counts(fleet_op)
        if not main_occ and not van_occ:
            logger.info(f'[TW-Hard] {fleet_op} already empty, skipping clear')
            return True
        for attempt in range(2):
            self.device.click(fleet_op._clear)
            confirm_timer = Timer(2.5, count=5).start()
            for _ in self.loop():
                if self.handle_popup_confirm(str(fleet_op._clear)):
                    self.device.sleep(0.5)
                    self.device.screenshot()
                    break
                if confirm_timer.reached():
                    self.device.screenshot()
                    break
            main_occ, van_occ, _ = self._tw_hard_slot_counts(fleet_op)
            if not main_occ and not van_occ:
                return True
            logger.warning(f'[TW-Hard] {fleet_op} clear attempt {attempt + 1} left slots main={main_occ}, van={van_occ}')
        return False

    def _tw_hard_slot_counts(self, fleet_op):
        yc = (fleet_op._clear.button[1] + fleet_op._clear.button[3]) // 2
        img = self.device.image
        main_occ = [i for i in range(3) if self._tw_slot_occupied(img, self._TW_HARD_SLOT_XS[i], yc)]
        van_occ = [i for i in range(3, 6) if self._tw_slot_occupied(img, self._TW_HARD_SLOT_XS[i], yc)]
        return main_occ, van_occ, yc

    def _tw_card_is_npc(self, img, x0, y0):
        # NPC badge sits in top-left of card (shifted down when mood badge is shown)
        crop = img[y0 + 20:y0 + 95, x0 + 5:x0 + 70]
        if crop.size == 0:
            return False
        r = crop[:, :, 0].astype(np.int16)
        g = crop[:, :, 1].astype(np.int16)
        b = crop[:, :, 2].astype(np.int16)
        pink = int(np.sum((r > 170) & (b > 140) & (g < 150)))
        return pink >= 25

    def _tw_filter_btn_selected(self, img, x, y):
        # Selected blue filter buttons have strong B - R contrast (e.g. ~[68,125,198])
        patch = img[max(0, y - 8):y + 8, max(0, x - 30):x + 30]
        if patch.size == 0:
            return False
        mean_rgb = patch.mean(axis=(0, 1))
        return float(mean_rgb[2] - mean_rgb[0]) > 45.0

    def _tw_card_has_ship(self, img, x0, y0):
        patch = img[y0 + 30:y0 + 165, x0 + 15:x0 + 123]
        if patch.size == 0:
            return False
        return float(np.std(patch)) > 18.0

    def _tw_hard_pick_lowest_ship(self, slot_xy):
        from module.retire.assets import (
            DOCK_CHECK, DOCK_EMPTY, DOCK_FILTER, DOCK_FILTER_CONFIRM,
            SORT_ASC, SORT_DESC, SORTING_CLICK,
        )
        from module.retire.dock import CARD_GRIDS

        # Open Dock picker by clicking empty slot
        self.device.click(Button(
            area=(slot_xy[0] - 12, slot_xy[1] - 12, slot_xy[0] + 12, slot_xy[1] + 12),
            color=(), button=(slot_xy[0] - 12, slot_xy[1] - 12, slot_xy[0] + 12, slot_xy[1] + 12),
            name='TW_HARD_SLOT'
        ))
        open_timer = Timer(5, count=10).start()
        for _ in self.loop():
            if self.appear(DOCK_CHECK, offset=(20, 20)):
                break
            if open_timer.reached():
                logger.warning('[TW-Hard] Dock picker did not open')
                return False

        # Open filter modal -> sort=level, rarity=common
        self.device.click(DOCK_FILTER)
        f_timer = Timer(4, count=8).start()
        for _ in self.loop():
            if self.appear(DOCK_FILTER_CONFIRM, offset=(20, 60)):
                break
            if f_timer.reached():
                logger.warning('[TW-Hard] Filter modal did not open')
                break
        if self.appear(DOCK_FILTER_CONFIRM, offset=(20, 60)):
            self.device.sleep(0.3)
            self.device.screenshot()
            f_img = self.device.image
            lx, ly = self._TW_HARD_FILTER_SORT_LEVEL
            cx_r, cy_r = self._TW_HARD_FILTER_RARITY_COMMON
            # Always tap level sort
            self.device.adb_shell(['input', 'tap', str(lx), str(ly)])
            self.device.sleep(0.3)
            # Rarity buttons toggle on/off: only tap Common if not already selected
            if not self._tw_filter_btn_selected(f_img, cx_r, cy_r):
                self.device.adb_shell(['input', 'tap', str(cx_r), str(cy_r)])
                self.device.sleep(0.3)
            self.device.click(DOCK_FILTER_CONFIRM)
            self.device.sleep(1.0)
            self.device.screenshot()

        # Ensure Ascending sort using brightness comparison of top vs bottom triangle
        s_img = self.device.image
        asc_b = float(s_img[22:26, 1014:1019].mean())
        desc_b = float(s_img[29:33, 1014:1019].mean())
        if desc_b > asc_b + 5.0 or (self.appear(SORT_DESC, offset=(15, 15)) and not self.appear(SORT_ASC, offset=(15, 15))):
            self.device.click(SORTING_CLICK)
            self.device.sleep(1.0)
            self.device.screenshot()

        # Fallback to rarity=all if no Common ships available for this slot type
        if self.appear(DOCK_EMPTY):
            logger.info('[TW-Hard] No Common ships for slot, falling back to rarity=all')
            self.device.click(DOCK_FILTER)
            self.device.sleep(0.8)
            self.device.screenshot()
            if self.appear(DOCK_FILTER_CONFIRM, offset=(20, 60)):
                self.device.adb_shell(['input', 'tap', str(self._TW_HARD_FILTER_RARITY_ALL[0]), str(self._TW_HARD_FILTER_RARITY_ALL[1])])
                self.device.sleep(0.3)
                self.device.click(DOCK_FILTER_CONFIRM)
                self.device.sleep(1.0)
                self.device.screenshot()

        # Pick first non-NPC occupied card in CARD_GRIDS
        img = self.device.image
        chosen = None
        for btn in CARD_GRIDS.buttons:
            x0, y0 = btn.area[0], btn.area[1]
            if not self._tw_card_has_ship(img, x0, y0):
                continue
            if self._tw_card_is_npc(img, x0, y0):
                logger.info(f'[TW-Hard] Skipping NPC card at ({x0}, {y0})')
                continue
            chosen = btn
            break
        if chosen is None:
            logger.warning('[TW-Hard] No valid ship card found on page 1')
            return False

        self.device.click(chosen)
        self.device.sleep(0.5)
        cx, cy = self._TW_HARD_PICKER_CONFIRM
        self.device.adb_shell(['input', 'tap', str(cx), str(cy)])
        close_timer = Timer(5, count=10).start()
        for _ in self.loop():
            if not self.appear(DOCK_CHECK, offset=(20, 20)):
                break
            if close_timer.reached():
                logger.warning('[TW-Hard] Dock picker did not close after confirm')
                return False
        self.device.sleep(0.4)
        self.device.screenshot()
        if not self._tw_slot_occupied(self.device.image, slot_xy[0], slot_xy[1]):
            logger.warning(f'[TW-Hard] Slot at {slot_xy} still empty after pick confirm')
            return False
        return True

    def _tw_hard_prepare_minimal(self, fleet_1, fleet_2, submarine):
        cmd = self.config.task.command
        if cmd == 'Hard':
            need_f1 = fleet_1.is_hard() and (self.config.Hard_HardFleet == 1)
            need_f2 = fleet_2.is_hard() and (self.config.Hard_HardFleet == 2)
        else:
            need_f1 = fleet_1.is_hard() and bool(self.config.Fleet_Fleet1)
            need_f2 = fleet_2.is_hard() and bool(self.config.Fleet_Fleet2)

        built_any = False
        for fleet_op, need in ((fleet_1, need_f1), (fleet_2, need_f2)):
            if not fleet_op.is_hard():
                continue
            if not need:
                if fleet_op.allow():
                    m_u, v_u, _ = self._tw_hard_slot_counts(fleet_op)
                    if m_u or v_u:
                        logger.info(f'[TW-Hard] Clearing unused fleet {fleet_op} (main={m_u}, van={v_u})')
                        self._tw_hard_clear_fleet(fleet_op)
                    else:
                        logger.info(f'[TW-Hard] Unused fleet {fleet_op} already empty')
                continue

            main_occ, van_occ, yc = self._tw_hard_slot_counts(fleet_op)
            logger.info(f'[TW-Hard] {fleet_op} current slots: main={main_occ}, van={van_occ}, yc={yc}')
            if len(main_occ) == 1 and len(van_occ) == 1:
                logger.info(f'[TW-Hard] {fleet_op} already 1+1 low-cost, keeping')
                built_any = True
                continue

            try:
                if main_occ or van_occ:
                    logger.info(f'[TW-Hard] Clearing {fleet_op} to rebuild 1+1 low-cost')
                    self._tw_hard_clear_fleet(fleet_op)
                    _, _, yc = self._tw_hard_slot_counts(fleet_op)

                ok_m = self._tw_hard_pick_lowest_ship((self._TW_HARD_SLOT_XS[0], yc))
                ok_v = self._tw_hard_pick_lowest_ship((self._TW_HARD_SLOT_XS[3], yc)) if ok_m else False
                if ok_m and ok_v:
                    logger.info(f'[TW-Hard] Built 1+1 low-cost fleet for {fleet_op}')
                    built_any = True
                else:
                    logger.warning(f'[TW-Hard] 1+1 build incomplete (main={ok_m}, van={ok_v}), falling back to 推薦 for {fleet_op}')
                    self.device.click(fleet_op._advice)
                    self.device.sleep(1.0)
                    self.device.screenshot()
            except Exception as e:
                logger.warning(f'[TW-Hard] 1+1 build error ({e}), falling back to 推薦 for {fleet_op}')
                self.device.click(fleet_op._advice)
                self.device.sleep(1.0)
                self.device.screenshot()

        self._tw_hard_used_minimal = built_any
        h1, h2, h3 = fleet_1.is_hard_satisfied(), fleet_2.is_hard_satisfied(), submarine.is_hard_satisfied()
        logger.info(f'[TW-Hard] Re-checked Hard satisfied: Fleet_1: {h1}, Fleet_2: {h2}, Submarine: {h3}')
        return h1, h2, h3

    def _tw_hard_fallback_recommend(self):
        logger.warning('[TW-Hard] 1+1 rejected by server, falling back to 推薦')
        fleet_1 = FleetOperator(
            choose=FLEET_1_CHOOSE, advice=FLEET_1_ADVICE, bar=FLEET_1_BAR, clear=FLEET_1_CLEAR,
            in_use=FLEET_1_IN_USE, hard_satisfied=FLEET_1_HARD_SATIESFIED, main=self)
        fleet_2 = FleetOperator(
            choose=FLEET_2_CHOOSE, advice=FLEET_2_ADVICE, bar=FLEET_2_BAR, clear=FLEET_2_CLEAR,
            in_use=FLEET_2_IN_USE, hard_satisfied=FLEET_2_HARD_SATIESFIED, main=self)
        cmd = self.config.task.command
        need_f1 = fleet_1.is_hard() and (self.config.Hard_HardFleet == 1 if cmd == 'Hard' else bool(self.config.Fleet_Fleet1))
        need_f2 = fleet_2.is_hard() and (self.config.Hard_HardFleet == 2 if cmd == 'Hard' else bool(self.config.Fleet_Fleet2))
        if need_f1:
            self.device.click(fleet_1._advice)
            self.device.sleep(0.8)
        if need_f2:
            self.device.click(fleet_2._advice)
            self.device.sleep(0.8)
        self._tw_hard_used_minimal = False
        self.device.screenshot()

    def fleet_preparation(self):
        """Change fleets.

        Returns:
            bool: True if changed.
        """
        logger.info(f'Using fleet: {[self.config.Fleet_Fleet1, self.config.Fleet_Fleet2, self.config.Submarine_Fleet]}')
        if self.map_fleet_checked:
            return False

        if self.appear(FLEET_1_CLEAR, offset=FleetOperator.OFFSET):
            AUTO_SEARCH_SET_MOB.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_BOSS.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_ALL.load_offset(FLEET_1_CLEAR)
            AUTO_SEARCH_SET_STANDBY.load_offset(FLEET_1_CLEAR)
        if self.appear(SUBMARINE_CLEAR, offset=FleetOperator.OFFSET):
            AUTO_SEARCH_SET_SUB_AUTO.load_offset(SUBMARINE_CLEAR)
            AUTO_SEARCH_SET_SUB_STANDBY.load_offset(SUBMARINE_CLEAR)

        fleet_1 = FleetOperator(
            choose=FLEET_1_CHOOSE, advice=FLEET_1_ADVICE, bar=FLEET_1_BAR, clear=FLEET_1_CLEAR,
            in_use=FLEET_1_IN_USE, hard_satisfied=FLEET_1_HARD_SATIESFIED, main=self)
        y = FLEET_1_CLEAR.button[1] - FLEET_1_CLEAR.area[1]
        if y < -10:
            logger.info('FLEET_1_CLEAR moves up, load W15 assets')
            in_use = FLEET_2_IN_USE_W15
        else:
            in_use = FLEET_2_IN_USE
        fleet_2 = FleetOperator(
            choose=FLEET_2_CHOOSE, advice=FLEET_2_ADVICE, bar=FLEET_2_BAR, clear=FLEET_2_CLEAR,
            in_use=in_use, hard_satisfied=FLEET_2_HARD_SATIESFIED, main=self)
        submarine = FleetOperator(
            choose=SUBMARINE_CHOOSE, advice=SUBMARINE_ADVICE, bar=SUBMARINE_BAR, clear=SUBMARINE_CLEAR,
            in_use=SUBMARINE_IN_USE, hard_satisfied=SUBMARINE_HARD_SATIESFIED, main=self)

        # Check if ship is prepared in hard mode
        h1, h2, h3 = fleet_1.is_hard_satisfied(), fleet_2.is_hard_satisfied(), submarine.is_hard_satisfied()
        logger.info(f'Hard satisfied: Fleet_1: {h1}, Fleet_2: {h2}, Submarine: {h3}')
        if self.config.SERVER in ['cn', 'en', 'jp']:
            if self.config.Fleet_Fleet1:
                fleet_1.raise_hard_not_satisfied()
            if self.config.Fleet_Fleet2:
                fleet_2.raise_hard_not_satisfied()
            if self.config.Submarine_Fleet:
                submarine.raise_hard_not_satisfied()
        elif self.config.SERVER == 'tw' and (h1 is not None or h2 is not None):
            h1, h2, h3 = self._tw_hard_prepare_minimal(fleet_1, fleet_2, submarine)

        # Skip fleet preparation in hard mode
        self.map_is_hard_mode = bool(h1 or h2 or h3 or (self.config.SERVER == 'tw' and getattr(self, '_tw_hard_used_minimal', False)))
        if self.map_is_hard_mode:
            logger.info('Hard Campaign. No fleet preparation')
            # Clear submarine if user did not set a submarine fleet
            if submarine.allow():
                if self.config.Submarine_Fleet:
                    pass
                else:
                    submarine.clear()
            else:
                self.config.SUBMARINE = 0
            return False

        # Submarine.
        # cache submarine.allow() to avoid inconsistency after setting fleet_2
        # because the expanded fleet_2 may cover submarine buttons
        map_allow_submarine = submarine.allow()
        logger.attr('map_allow_submarine', map_allow_submarine)
        if map_allow_submarine:
            if self.config.Submarine_Fleet:
                if fleet_2.allow():
                    self.device.click(fleet_2._clear)
                    # no need to take new screenshot, because submarine check does not need the fleet 2 part
                submarine.ensure_to_be(self.config.Submarine_Fleet)
            else:
                # clear submarine and fleet2 together using simple click
                # this is faster because no need to wait clicking animation to disappear
                # click success can be guaranteed by later calls of clear()
                op = False
                if fleet_2.allow():
                    self.device.click(fleet_2._clear)
                    op = True
                if submarine.allow():
                    self.device.click(submarine._clear)
                    op = True
                if op:
                    self.device.screenshot()

        # No need, this may clear FLEET_2 by mistake, clear FLEET_2 in map config.
        # if not fleet_2.allow():
        #     self.config.FLEET_2 = 0

        if self.config.Fleet_Fleet2:
            # Using both fleets.
            # Force to set it again.
            # Fleets may reversed, because AL no longer treat the fleet with smaller index as first fleet
            fleet_2.clear()
            fleet_1.ensure_to_be(self.config.Fleet_Fleet1)
            fleet_2.ensure_to_be(self.config.Fleet_Fleet2)
        else:
            # Not using fleet 2.
            if fleet_2.allow():
                fleet_2.clear()
            fleet_1.ensure_to_be(self.config.Fleet_Fleet1)

        # Check if submarine is empty again.
        if map_allow_submarine:
            if self.config.Submarine_Fleet:
                pass
            else:
                submarine.clear()
        else:
            self.config.SUBMARINE = 0

        return True
