# Зависимости и лицензии

Срез зависимостей: 14.12.2026. Python фиксируется в [requirements.txt](requirements.txt) и [requirements-dev.txt](requirements-dev.txt), включая транзитивные пакеты; исходные списки — *.in. Веб — [package-lock.json](web/package-lock.json). Проверка лицензий ниже по метаданным установленных пакетов, не юридическое заключение.

| Компонент | Проверенная версия | Лицензия |
|---|---|---|
| FastAPI / Uvicorn / python-multipart | 0.141.1 / 0.52.1 / 0.0.32 | MIT / BSD-3-Clause / Apache-2.0 |
| SQLAlchemy / psycopg | 2.0.59 / 3.3.10 | MIT / LGPL-3.0-only |
| Pandas / openpyxl / defusedxml | 2.2.3 / 3.1.5 / 0.7.1 | BSD-3-Clause / MIT / PSFL |
| pypdf / pypdfium2 | 6.21.4 / 5.13.0 | BSD-3-Clause / BSD-3-Clause, Apache-2.0 и лицензии компонентов PDFium |
| Pillow / ReportLab | 13.0.0 / 4.4.10 | MIT-CMU / BSD-style |
| argon2-cffi / google-auth / requests | 25.1.0 / 2.63.6 / 2.34.2 | MIT / Apache-2.0 / Apache-2.0 |
| PostgreSQL / Tesseract | 16.2 / 5.5.0 | PostgreSQL License / Apache-2.0 |
| Next.js / React и React DOM | 16.5.1 / 19.3.1 | MIT |
| Lucide React / Manrope (Fontsource Variable) | 1.91.0 / 5.3.2 | ISC / OFL-1.1 |
| TypeScript / Prettier | 5.9.3 / 3.6.2 | Apache-2.0 / MIT |
| pytest / Ruff / HTTPX / Playwright | 9.2.0 / 0.17.7 / 0.28.1 / 1.62.0 | MIT / MIT / BSD-3-Clause / Apache-2.0 |

Сборка не включает в Git репозиторий двоичные дистрибутивы сторонних средств. DejaVu Sans устанавливается через пакет ОС. При распространении готового контейнера сохраняйте уведомления из дистрибутивов, особенно [pypdfium2 и PDFium](https://pypdfium2.readthedocs.io/en/stable/), PostgreSQL, шрифтов и библиотек LGPL. PyMuPDF здесь не используется. FFmpeg нужен только для опциональной записи демонстрации. Права на код проекта этой ведомостью не передаются.
