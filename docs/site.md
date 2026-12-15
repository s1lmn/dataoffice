# DataOffice · материалы для eloshkarev.ru

**RU / Сверка продаж, возвратов и банковских выписок**

Когда возврат приходит после закрытия отчёта, менеджеру важно понять, почему изменился итог. DataOffice сопоставляет заказы с платежами, оставляет спорные строки на проверке и показывает разницу между двумя выгрузками до конкретной операции. Исходные данные сохраняются.

В учебном магазине из 500 заказов автоматически сверены 480. На примере SO-0491 видно, почему 100 ₽ возврата уменьшают вклад ровно на 96 ₽. Две выгрузки XLSX повторно открыты и сохранены в LibreOffice Calc. Синтетический проект, не клиентское внедрение.

**EN / Trace a refund from bank entry to Excel report**

A late refund changes the current report without rewriting the previous one. DataOffice matches payments, holds exceptions for review and traces each difference to its source. In the synthetic store, 480 of 500 orders matched automatically. The demo explains why a ₽100 refund reduced one order’s contribution by ₽96. Two XLSX files were independently re-saved in local LibreOffice Calc. Portfolio project, not a client deployment.

**Технологии** · FastAPI, Python, PostgreSQL / SQLite, Tesseract, Next.js, TypeScript, openpyxl.

[Открыть пример / Try the demo](../public-demo/index.html) · [Кадр для карточки](screenshots/08-public-review.png) · [Рабочая сверка](screenshots/07-snapshot-bridge.png) · [Видео без звука](demo.mp4) · [Код](https://github.com/s1lmn/dataoffice) · [Протокол](../TEST_REPORT.md)

Подпись к изображению: «Два снимка одного заказа и комиссия, которая изменила итог». Для самостоятельной публикации скопируйте только три файла из public-demo в отдельную папку, сохранив относительные пути. Не публикуйте рабочий сервер.
