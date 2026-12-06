"""输入控制模块：使用 pynput 执行鼠标/键盘事件，无图形环境时降级为空操作。"""

try:
    from pynput import mouse, keyboard
    _mouse = mouse.Controller()
    _keyboard = keyboard.Controller()
    _HAS_PYNPUT = True
except Exception:
    _HAS_PYNPUT = False


if _HAS_PYNPUT:
    _MOUSE_BUTTONS = {
        "left": mouse.Button.left, "right": mouse.Button.right, "middle": mouse.Button.middle,
    }
    _SPECIAL_KEYS = {
        "Enter": keyboard.Key.enter, "Backspace": keyboard.Key.backspace, "Tab": keyboard.Key.tab,
        "Escape": keyboard.Key.esc, "Esc": keyboard.Key.esc, "Delete": keyboard.Key.delete,
        "ArrowUp": keyboard.Key.up, "ArrowDown": keyboard.Key.down,
        "ArrowLeft": keyboard.Key.left, "ArrowRight": keyboard.Key.right,
        "Shift": keyboard.Key.shift, "ShiftLeft": keyboard.Key.shift_l, "ShiftRight": keyboard.Key.shift_r,
        "Control": keyboard.Key.ctrl, "ControlLeft": keyboard.Key.ctrl_l, "ControlRight": keyboard.Key.ctrl_r,
        "Alt": keyboard.Key.alt, "AltLeft": keyboard.Key.alt_l, "AltRight": keyboard.Key.alt_gr,
        " ": keyboard.Key.space, "Space": keyboard.Key.space, "CapsLock": keyboard.Key.caps_lock,
        "Home": keyboard.Key.home, "End": keyboard.Key.end, "PageUp": keyboard.Key.page_up,
        "PageDown": keyboard.Key.page_down, "Insert": keyboard.Key.insert, "Menu": keyboard.Key.menu,
        "Pause": keyboard.Key.pause, "NumLock": keyboard.Key.num_lock, "ScrollLock": keyboard.Key.scroll_lock,
    }

    def _resolve_key(key):
        if not key:
            return None
        if key in _SPECIAL_KEYS:
            return _SPECIAL_KEYS[key]
        if len(key) == 1:
            return key
        if key.startswith("F") and key[1:].isdigit():
            return getattr(keyboard.Key, "f" + key[1:], None)
        return None

    def execute_input(event: dict):
        action = event.get("action")
        try:
            if action == "mouse_move":
                _mouse.position = (int(event["x"]), int(event["y"]))
            elif action == "mouse_click":
                btn = _MOUSE_BUTTONS.get(event.get("button"), mouse.Button.left)
                if event.get("down"):
                    _mouse.press(btn)
                else:
                    _mouse.release(btn)
            elif action == "mouse_scroll":
                _mouse.scroll(int(event.get("dx", 0)), int(event.get("dy", 0)))
            elif action == "key_down":
                k = _resolve_key(event.get("key", ""))
                if k:
                    _keyboard.press(k)
            elif action == "key_up":
                k = _resolve_key(event.get("key", ""))
                if k:
                    _keyboard.release(k)
        except Exception:
            pass
else:
    def execute_input(event: dict):
        pass
