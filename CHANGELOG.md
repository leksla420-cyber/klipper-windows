# Changelog / Изменения

## 0.1.1

- Closing the Fluidd window stops Klipper and Moonraker. During a print it
  asks first; "No" keeps printing in the background.
- Закрытие окна Fluidd останавливает Klipper и Moonraker. Во время печати
  сначала спрашивает; «Нет» — печать продолжается в фоне.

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
