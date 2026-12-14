# CSG v2.0 — ТЗ и контрольная точка

Базовый master: b3c0be10f713e8d32c5e954426aa8f42cdb77821. Владелец: текущая задача; техническая ветка setup/guard-additions-20261215. Согласовано пользователем 15.12.2026: постановка и реализация расширения существующего Guard, не публикация в обход защиты.

| ID | Требование | Проверка |
|---|---|---|
| CSG-01 | Legacy replacements без миграции | существующий regression suite |
| CSG-02 | Точный путь и SHA-256 | valid addition, wrong hash |
| CSG-03 | Бинарные файлы | binary addition |
| CSG-04 | Смешанное согласование | mixed replacement and addition |
| CSG-05 | Полный diff | missing, extra, wrong hash |
| CSG-06 | Запрет удаления, перезаписи, symlink и executable | deletion, invalid paths, mode |
| CSG-07 | Доверенный BASE, защищённая инфраструктура, approval-only | untrusted HEAD, approval-only with content, invalid paths |
| CSG-08 | Регрессия master и NEW | existing and new tests |
| CSG-09 | Документация и реестр | README, запись Notion |

Принятые ограничения: новые файлы только в именованных разделах, ASCII-пути, 100 добавлений и 20 замен на манифест, прежний лимит 256000 байт. Не разрешать корневые build-файлы, hidden-пути, изменение инфраструктуры через обычный манифест. Файлы сайта, production workflow, Ruleset и dispatcher не меняются. Техническая ветка запускает существующий изолированный self-test workflow.

Следующий gate: self-tests и отдельное ручное административное принятие технического PR. Старый guard ожидаемо не принимает правки своего кода; это не основание отключать защиту. После merge — реальный approval-only PR для id-draft и проверка реализации из свежего master. Сайт не опубликован.
