import sys, time
from selenium import webdriver
from selenium.webdriver.common.by import By
for name in ("Safari", "Firefox"):
    try:
        d = getattr(webdriver, name)(); d.set_window_size(1400, 950)
        d.get("http://localhost:8765/"); time.sleep(3)
        box = d.find_element(By.ID, "board"); worst = 0
        for ch in "#e2e4? g1f3? f1c4?":
            t = time.time(); box.send_keys(ch); worst = max(worst, time.time() - t)
        time.sleep(2); d.save_screenshot(f"out/{name.lower()}.png")
        print("BR|", name, d.capabilities.get("browserVersion"), "slowest key s", round(worst, 2)); d.quit()
    except Exception as e: print("BR|", name, "error", repr(e)[:400])
