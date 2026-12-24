from module.base.button import Button
from module.logger import logger

# Measured at 1280x720 on Azur Lane TW (com.hkmanjuu.azurlane.gp) login expiry & Facebook OAuth flow:
#   1. "帳號登入" modal -> "密碼登入" tab (dc_check.png)
#   2. "帳號登入" modal -> "快速登入" tab, agreement unchecked (fb_step1.png)
#   3. "帳號登入" modal -> "快速登入" tab, agreement checked (fb_step2.png)
#   4. Chrome Custom Tab m.facebook.com cached OAuth confirmation (fb_step4.png)
#   Note: dimmed "加載中..." overlay (fb_step5.png) is intentionally ignored until it clears.
#   Safety: if m.facebook.com asks for password, 2FA, or CAPTCHA (no full-width blue Continue +
#   gray Cancel button pair), this handler logs a warning and does NOT click anything.

TW_FB_QUICK_TAB = Button(
    area=(743, 213, 824, 231),
    color=(120, 120, 120),
    button=(748, 212, 819, 232),
    name='TW_FB_QUICK_TAB',
)

TW_FB_AGREE = Button(
    area=(390, 466, 419, 495),
    color=(255, 255, 255),
    button=(394, 470, 415, 491),
    name='TW_FB_AGREE',
)

TW_FB_LOGIN_BTN = Button(
    area=(744, 533, 886, 569),
    color=(24, 119, 242),
    button=(750, 536, 880, 566),
    name='TW_FB_LOGIN_BTN',
)

TW_FB_OAUTH_CONTINUE = Button(
    area=(24, 564, 1256, 623),
    color=(27, 116, 228),
    button=(320, 574, 960, 614),
    name='TW_FB_OAUTH_CONTINUE',
)


def _blue_count(image, x1, y1, x2, y2, min_b=190, max_r=60, min_g=90, max_g=170, step_x=1, step_y=1) -> int:
    crop = image[y1:y2:step_y, x1:x2:step_x, :3]
    r = crop[:, :, 0]
    g = crop[:, :, 1]
    b = crop[:, :, 2]
    return int(((b > min_b) & (r < max_r) & (g > min_g) & (g < max_g)).sum())


def detect_tw_fb_login_state(image) -> str:
    """
    Detect the current TW Facebook re-login screen state at 1280x720.

    Returns one of:
        'oauth_continue': Chrome Custom Tab m.facebook.com cached "以 ... 的身份继续" screen
        'oauth_blocked': Chrome Custom Tab Facebook page without cached Continue button (password/2FA/CAPTCHA)
        'quick_checked': TW Quick Login tab with user agreement checked
        'quick_unchecked': TW Quick Login tab with user agreement unchecked
        'password_tab': TW Password Login tab (needs switching to Quick Login)
        'none': not a recognized login screen (including dimmed loading overlay & title screen)
    """
    if image is None or len(image.shape) < 3:
        return 'none'
    if image.shape[0] != 720 or image.shape[1] != 1280:
        return 'none'

    # Dark Chrome Custom Tab toolbar check (y=55, 75, 95; x=250..900 step 10)
    tb_crop = image[55:100:20, 250:900:10, :3]
    tb_dark = int((tb_crop.max(axis=2) < 60).sum())

    if tb_dark >= 150:
        fb_logo = _blue_count(image, 20, 140, 78, 196, min_b=200, max_r=60, min_g=90, max_g=170)
        if fb_logo >= 600:
            fb_cont = _blue_count(image, 60, 568, 1220, 618, min_b=190, max_r=60, min_g=90, max_g=170, step_x=10, step_y=5)
            canc_crop = image[642:690:6, 60:1220:10, :3]
            cr = canc_crop[:, :, 0].astype(int)
            cb = canc_crop[:, :, 2].astype(int)
            fb_canc = int(((cr >= 215) & (cr <= 242) & (abs(cr - cb) < 15)).sum())
            if fb_cont >= 700 and fb_canc >= 600:
                return 'oauth_continue'
            return 'oauth_blocked'
        return 'none'

    # TW "帳號登入" bright white card check (automatically skips dimmed "加載中..." overlay)
    w_top = int((image[145:195, 360:420, :3].min(axis=2) > 240).sum())
    if w_top < 2500:
        return 'none'
    w_bot = int((image[520:575, 360:385, :3].min(axis=2) > 240).sum())
    if w_bot < 1000:
        return 'none'

    hdr_crop = image[165:195, 600:740, :3]
    hr = hdr_crop[:, :, 0].astype(int)
    hb = hdr_crop[:, :, 2].astype(int)
    hdr_blue = int(((hb > 160) & ((hb - hr) > 50)).sum())
    if hdr_blue < 400:
        return 'none'

    # Distinguish Quick Login tab vs Password Login tab via Facebook icon + Google red arc
    fb_card = _blue_count(image, 740, 530, 785, 572, min_b=200, max_r=60, min_g=90, max_g=170)
    gg_crop = image[520:578, 385:440, :3]
    gg_red = int(((gg_crop[:, :, 0] > 200) & (gg_crop[:, :, 1] < 100) & (gg_crop[:, :, 2] < 100)).sum())

    if fb_card >= 500 and gg_red >= 80:
        cb_crop = image[466:496, 390:420, :3]
        cbr = cb_crop[:, :, 0].astype(int)
        cbb = cb_crop[:, :, 2].astype(int)
        cb_blue = int(((cbb > 160) & ((cbb - cbr) > 40)).sum())
        if cb_blue >= 80:
            return 'quick_checked'
        return 'quick_unchecked'

    return 'password_tab'


def _click_with_interval(main, button: Button, interval: float, sleep_after: float = 0.0) -> bool:
    timer = main.get_interval_timer(button, interval=interval)
    if not timer.reached():
        return False
    main.device.click(button)
    main.interval_reset(button, interval=interval)
    if sleep_after > 0:
        main.device.sleep(sleep_after)
    return True


def close_tw_oauth_browser(main) -> None:
    """
    Close any leftover Chrome Custom Tab opened by Facebook OAuth so it cannot
    cover Azur Lane TW across `app_restart()` / `app_stop()`.
    """
    try:
        main.device.adb_shell(['am', 'force-stop', 'com.android.chromium'])
    except Exception as e:
        logger.warning(f'[TW-FB-Login] Failed to close com.android.chromium: {e}')


def handle_tw_facebook_login(main) -> bool:
    """
    Handle TW login session expiry using cached Facebook OAuth flow.
    Only active for SERVER == 'tw'. Never enters passwords or bypasses 2FA/CAPTCHA.

    Returns:
        bool: True if a login step was clicked, False otherwise.
    """
    if getattr(main.config, 'SERVER', None) != 'tw':
        return False
    image = getattr(main.device, 'image', None)
    state = detect_tw_fb_login_state(image)

    if state == 'password_tab':
        if _click_with_interval(main, TW_FB_QUICK_TAB, interval=2, sleep_after=0.6):
            logger.info('[TW-FB-Login] Switching login modal to Quick Login tab')
            return True
    elif state == 'quick_unchecked':
        if _click_with_interval(main, TW_FB_AGREE, interval=2, sleep_after=0.5):
            logger.info('[TW-FB-Login] Checking user agreement checkbox')
            main.interval_clear(TW_FB_LOGIN_BTN)
            return True
    elif state == 'quick_checked':
        if _click_with_interval(main, TW_FB_LOGIN_BTN, interval=6):
            logger.info('[TW-FB-Login] Clicking Facebook login button')
            return True
    elif state == 'oauth_continue':
        if _click_with_interval(main, TW_FB_OAUTH_CONTINUE, interval=6):
            logger.info('[TW-FB-Login] Confirming cached Facebook OAuth login')
            # Give the game plenty of time to finish token exchange without double-clicking login buttons
            main.interval_reset(TW_FB_LOGIN_BTN, interval=15)
            main.interval_reset(TW_FB_QUICK_TAB, interval=15)
            main.interval_reset(TW_FB_AGREE, interval=15)
            main.interval_reset(Button(area=(0, 0, 1, 1), color=(), button=(0, 0, 1, 1), name='TW_FB_OAUTH_BLOCKED_WARN'), interval=10)
            return True
    elif state == 'oauth_blocked':
        timer = main.get_interval_timer('TW_FB_OAUTH_BLOCKED_WARN', interval=15)
        if timer.reached():
            logger.warning('[TW-FB-Login] Facebook OAuth requires manual action (login/2FA/CAPTCHA); not clicking')
            main.interval_reset(Button(area=(0, 0, 1, 1), color=(), button=(0, 0, 1, 1), name='TW_FB_OAUTH_BLOCKED_WARN'), interval=15)
    elif state == 'none' and image is not None and len(image.shape) >= 3 and image.shape[:2] == (720, 1280):
        tb_dark = int((image[55:100:20, 250:900:10, :3].max(axis=2) < 60).sum())
        if tb_dark >= 150:
            timer = main.get_interval_timer('TW_FB_OAUTH_WAIT_INFO', interval=20)
            if timer.reached():
                fb_logo = _blue_count(image, 20, 140, 78, 196, min_b=200, max_r=60, min_g=90, max_g=170)
                logger.info(f'[TW-FB-Login] Waiting for Facebook Custom Tab to finish loading (tb_dark={tb_dark}, fb_logo={fb_logo})')
                main.interval_reset(Button(area=(0, 0, 1, 1), color=(), button=(0, 0, 1, 1), name='TW_FB_OAUTH_WAIT_INFO'), interval=20)

    return False
