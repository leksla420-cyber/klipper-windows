# Changelog / Изменения

## 0.1.1 (beta)

- Closing the Fluidd window stops Klipper and Moonraker. During a print it
  asks first; "No" keeps printing in the background. Works with Edge/Chrome
  app windows and with Opera, Firefox, Brave and Vivaldi.
- New `-tray` archive: a Klipper icon next to the clock. Closing Fluidd
  does not stop anything; *Exit* in the icon's menu does. The menu also
  opens Fluidd, prints a file, opens `printer_data`, restarts Klipper and
  switches "stop when the Fluidd window is closed" on or off. The icon shows
  the print progress and notifies about finished prints, shutdowns and the
  printer coming back.
- No "a print is running" question when Klipper is already in shutdown.
- FIRMWARE_RESTART no longer hangs Klipper when the board is not answering
  (it stayed in "Startup" until a full restart).
- When Windows reports the board as not functioning (error 31), Klipper
  says to replug the USB cable and reconnects by itself after that.
- Windows 8.1:
  - Fluidd works in the last browsers for Windows 7/8.1 (Chromium 109,
    Firefox ESR 115): small polyfills added to Fluidd.
  - Klipper tells you when the board is plugged in but has no USB serial
    driver (install "USB Serial (CDC)" with Zadig).
  - The programs check for the Universal C Runtime that Python needs.
  - A hint when Internet Explorer is the default browser.
- The printer can be switched off and on: Klipper releases the USB port
  when the board is gone and reconnects by itself (FIRMWARE_RESTART) when
  it is back, also when Klipper was started with the printer off.
- Moonraker shows its memory use (was empty on Windows).
- A fresh Fluidd page is opened after Klipper was started, instead of an
  old tab without connection.
- Python files are precompiled: faster first start on slow PCs.

- Закрытие окна Fluidd останавливает Klipper и Moonraker. Во время печати
  сначала спрашивает; «Нет» — печать продолжается в фоне. Работает с
  окнами Edge/Chrome и с Opera, Firefox, Brave, Vivaldi.
- Новый архив `-tray`: значок Klipper у часов. Закрытие Fluidd ничего не
  останавливает, останавливает «Выход» в меню значка. Ещё в меню: открыть
  Fluidd, печать файла, папка `printer_data`, перезапуск Klipper и галочка
  «выключать при закрытии окна Fluidd». Значок показывает процент печати
  и уведомляет о конце печати, аварийной остановке и возвращении принтера.
- Нет вопроса «идёт печать», если Klipper уже в аварийной остановке.
- «Перезапустить прошивку» больше не вешает Klipper, когда плата не
  отвечает (он оставался в «Startup» до полного перезапуска).
- Если Windows пишет, что плата «не работает» (ошибка 31), Klipper просит
  переподключить USB-кабель и после этого подключается сам.
- Windows 8.1:
  - Fluidd работает в последних браузерах для Windows 7/8.1 (Chromium 109,
    Firefox ESR 115): в Fluidd добавлены недостающие функции.
  - Klipper сообщает, если плата подключена, но нет USB-драйвера (поставить
    «USB Serial (CDC)» через Zadig).
  - Программы проверяют, есть ли Universal C Runtime для Python.
  - Подсказка, если браузер по умолчанию — Internet Explorer.
- Принтер можно выключать и включать: Klipper отпускает USB-порт, когда
  плата пропала, и сам переподключается (FIRMWARE_RESTART), когда она
  вернулась. То же, если Klipper запущен при выключенном принтере.
- Moonraker показывает свою память (на Windows было пусто).
- После запуска Klipper открывается свежая страница Fluidd, а не старая
  вкладка без соединения.
- Python-файлы заранее скомпилированы: первый запуск быстрее на слабых ПК.

## 0.1.0 (beta)

- Klipper host on Windows (USB serial), Moonraker, Fluidd v1.38.1.
- Portable: bundled Python 3.13.17, data in `printer_data` next to the program.
- `Klipper.exe`, `Klipper Print.exe` (print G-code from any folder), `Klipper Stop.exe`.
- Linux `printer.cfg` files work without edits (serial ports, paths, includes,
  Linux-only sections are skipped with warnings).
- PC sleep is blocked while the printer is active.

---

- Klipper на Windows (USB), Moonraker, Fluidd v1.38.1.
- Portable: встроенный Python 3.13.17, данные в `printer_data` рядом с программой.
- `Klipper.exe`, `Klipper Print.exe` (печать G-code из любой папки), `Klipper Stop.exe`.
- `printer.cfg` с Linux работает без правок (порты, пути, include, линуксовые
  секции пропускаются с предупреждением).
- Компьютер не засыпает, пока принтер активен.
