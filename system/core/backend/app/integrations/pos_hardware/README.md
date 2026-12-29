# POS Hardware & Thermal Printing

طابعة إيصالات المحل: ورق 80 مم أو 58 مم من الإعدادات أو من الكاشير (F10)، والكلام اللي على الإيصال من الإعدادات.

Only the table (`pos_hardware_profiles`) is here. It is read and written in `platform/printing/roll.py`, so it works with
this module off. The screens are Settings › Receipts and the till's F10 (`sales/routes/documents.py`).

## Module ID
`pos_hardware`

## Category
pos

## Dependencies
pos, sales
