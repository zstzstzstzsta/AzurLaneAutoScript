from module.base.button import Button
from module.handler.assets import POPUP_CONFIRM
from module.logger import logger
from module.retire.assets import EQUIP_CONFIRM

# Measured at 1280x720 on Azur Lane TW post-retirement / enhancement equipment disassembly modal:
#   "訊息 INFORMATION" — "請選擇需要拆解的裝備，未選的裝備將放入倉庫"
EQUIP_MODAL_CANCEL = Button(
    area=(770, 578, 920, 624),
    color=(175, 91, 78),
    button=(775, 582, 915, 620),
    name='EQUIP_MODAL_CANCEL',
)

# Strictly non-SSR rarity checkboxes only.
# NEVER include `ALL` (cx=176) or `SSR` (cx=286) in clickable targets.
EQUIP_RARITY_BUTTONS = {
    'N': Button(
        area=(627, 587, 654, 615),
        color=(150, 150, 150),
        button=(632, 592, 650, 610),
        name='EQUIP_RARITY_N',
    ),
    'R': Button(
        area=(514, 587, 542, 615),
        color=(150, 150, 150),
        button=(519, 592, 537, 610),
        name='EQUIP_RARITY_R',
    ),
    'SR': Button(
        area=(394, 587, 420, 615),
        color=(150, 150, 150),
        button=(398, 592, 416, 610),
        name='EQUIP_RARITY_SR',
    ),
}

_RARITY_CENTERS_X = (
    ('N', 640),
    ('R', 528),
    ('SR', 407),
)


def _box_bright_count(image, x1, y1, x2, y2, threshold) -> int:
    crop = image[y1:y2, x1:x2, :3]
    return int((crop.mean(axis=2) > threshold).sum())


def is_equip_disassemble_modal(image) -> bool:
    """
    Detect the TW equipment disassembly modal (1280x720) by verifying both:
    - the red `取消` button at (760..935, 575..628)
    - the bright `全部` checkbox diamond outline at (160..194, 584..618)
    """
    if image is None or len(image.shape) < 3:
        return False
    if image.shape[0] != 720 or image.shape[1] != 1280:
        return False

    crop = image[575:628, 760:935, :3]
    r = crop[:, :, 0].astype(int)
    b = crop[:, :, 2].astype(int)
    red_cnt = int(((r > 150) & ((r - b) > 60)).sum())
    if red_cnt < 3000:
        return False

    all_outline = _box_bright_count(image, 160, 584, 194, 618, 175)
    return all_outline >= 25


def inspect_non_ssr_checkboxes(image) -> dict:
    """
    Inspect `N`, `R`, and `SR` checkbox diamond outlines (enabled vs disabled)
    and interiors (checked vs unchecked). Never touches `ALL` or `SSR`.
    """
    state = {}
    for rarity, cx in _RARITY_CENTERS_X:
        outline = _box_bright_count(image, cx - 17, 584, cx + 17, 618, 175)
        enabled = outline >= 25
        center = _box_bright_count(image, cx - 5, 596, cx + 6, 607, 150)
        checked = enabled and center >= 10
        state[rarity] = {
            'enabled': enabled,
            'checked': checked,
            'outline': outline,
            'center': center,
        }
    return state


def handle_equip_cancel_popup(main) -> bool:
    """
    Confirm the secondary popup after cancelling the equipment modal:
    "不進行任何操作，所有裝備會放入倉庫 是否退出？"
    """
    return main.appear_then_click(POPUP_CONFIRM, offset=(20, 50), interval=2)


def handle_equip_disassemble_confirm(main, clicked_rarities: set) -> str:
    """
    Inspect the TW equipment disassembly modal before clicking `EQUIP_CONFIRM`.

    Returns:
        'selected': clicked one or more unchecked non-SSR rarities (N/R/SR); caller should continue loop.
        'cancelled': only SSR equipment remains; clicked red Cancel to preserve in storage.
        'confirm': ready to proceed with clicking `EQUIP_CONFIRM`.
    """
    if getattr(main.config, 'SERVER', None) != 'tw':
        return 'confirm'
    image = getattr(main.device, 'image', None)
    if not is_equip_disassemble_modal(image):
        return 'confirm'

    state = inspect_non_ssr_checkboxes(image)
    enabled = [r for r in ('N', 'R', 'SR') if state[r]['enabled']]
    if not enabled:
        logger.info('[EquipDisassemble] Only SSR equipment remains; cancelling to preserve in storage')
        timer = main.get_interval_timer(EQUIP_MODAL_CANCEL, interval=2)
        if timer.reached():
            main.device.click(EQUIP_MODAL_CANCEL)
            main.interval_reset(EQUIP_MODAL_CANCEL, interval=2)
        return 'cancelled'

    to_click = [r for r in enabled if not state[r]['checked'] and r not in clicked_rarities]
    if to_click:
        logger.info(f'[EquipDisassemble] Selecting non-SSR rarities: {to_click} (state={state})')
        for r in to_click:
            main.device.click(EQUIP_RARITY_BUTTONS[r])
            clicked_rarities.add(r)
            main.device.sleep(0.2)
        main.interval_clear(EQUIP_CONFIRM)
        return 'selected'

    return 'confirm'
