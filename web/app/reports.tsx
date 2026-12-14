'use client';
import React, { useEffect, useState } from 'react';
import {
  ArrowDownToLine,
  ArrowRight,
  ArrowUpRight,
  ChartNoAxesCombined,
  CheckCircle2,
  ChevronRight,
  FileCheck2,
  FileSpreadsheet,
  Layers3,
  ReceiptText,
  ScanText,
  Scale,
  WalletMinimal,
} from 'lucide-react';
import {
  Badge,
  cash,
  dateLabel,
  Empty,
  issueTotal,
  Modal,
  num,
  Origin,
  Pairs,
  Paginator,
  rowsTotal,
  ru,
  short,
  Snapshot,
  Summary,
  timeLabel,
  useOffice,
} from './domain';

function Tile({
  title,
  value,
  caption,
  icon: Icon,
}: {
  title: string;
  value: string;
  caption: string;
  icon: typeof Scale;
}) {
  return (
    <section className="metric">
      <div>
        <span>{title}</span>
        <Icon />
      </div>
      <strong>{value}</strong>
      <small>{caption}</small>
    </section>
  );
}

function Revenue({ snapshot }: { snapshot: Snapshot }) {
  const { go } = useOffice();
  const [hover, setHover] = useState('');
  const raw = new Map<string, number>();
  snapshot.result.entries.forEach((row) =>
    raw.set(row.day, (raw.get(row.day) || 0) + Math.round(Number(row.net) * 100)),
  );
  const days = Array.from(raw.entries())
    .sort(([a], [b]) => a.localeCompare(b))
    .slice(-31);
  const peak = Math.max(...days.map(([, n]) => n), 100);
  const unit = Math.pow(10, Math.max(0, Math.floor(Math.log10(peak)) - 1));
  const top = Math.ceil(peak / (unit * 4)) * unit * 4;
  const cur = snapshot.result.summary.currency;
  return (
    <section className="panel revenue">
      <div className="section-head">
        <h2>Выручка по дням</h2>
        <button className="link" onClick={() => go('reports')}>
          К отчётам <ArrowUpRight />
        </button>
      </div>
      {days.length ? (
        <>
          <div className="chart-info">
            <i />
            {hover || dateLabel(days[0][0]) + ' – ' + dateLabel(days.at(-1)![0]) + ' · ' + cur}
          </div>
          <div className="chart">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="axis" style={{ top: 25 * i + '%' }}>
                <span>{num((top * (4 - i)) / 400)}</span>
              </div>
            ))}
            <div className="bars">
              {days.map(([day, n], i) => {
                const label = dateLabel(day) + ' · ' + cash(n / 100, cur);
                return (
                  <div
                    key={day}
                    className="bar"
                    tabIndex={0}
                    role="img"
                    aria-label={label}
                    title={label}
                    onFocus={() => setHover(label)}
                    onBlur={() => setHover('')}
                    onMouseEnter={() => setHover(label)}
                    onMouseLeave={() => setHover('')}
                  >
                    <div style={{ height: (n / top) * 100 + '%' }} />
                    {i % Math.ceil(days.length / 5) === 0 && <span>{dateLabel(day)}</span>}
                  </div>
                );
              })}
            </div>
          </div>
          {raw.size > 31 && <small>Последний 31 день с заказами</small>}
        </>
      ) : (
        <Empty>Нет сверенных заказов в этом периоде</Empty>
      )}
    </section>
  );
}

function Ring() {
  const { ws, go } = useOffice();
  const all = Object.values(ws.counts).reduce((a, b) => a + b, 0);
  const matching = (ws.counts.matched || 0) + (ws.counts.manual || 0);
  const groups: [string, string, number, string][] = [
    ['', 'Сверено', matching, '#00856b'],
    ['partial', 'Частично', ws.counts.partial || 0, '#eca848'],
    ['ambiguous', 'Спорные', ws.counts.ambiguous || 0, '#e17b5a'],
    ['unmatched', 'Без оплаты', ws.counts.unmatched || 0, '#b3c2c9'],
  ];
  if (ws.counts.rejected) groups.push(['rejected', 'Отклонено', ws.counts.rejected, '#a083c2']);
  let from = 0;
  const gradient = groups
    .map(([, _, n, color]) => {
      const start = from;
      from += (n * 100) / all;
      return color + ' ' + start + '% ' + from + '%';
    })
    .join(',');
  return (
    <section className="panel reconcile">
      <div className="section-head">
        <h2>Сверка заказов</h2>
        <button aria-label="Открыть сверку" className="icon" onClick={() => go('matches')}>
          <ArrowUpRight />
        </button>
      </div>
      {all ? (
        <>
          <div className="ring" style={{ background: 'conic-gradient(' + gradient + ')' }}>
            <div>
              <strong>{num((100 * matching) / all)}%</strong>
              <small>сверено</small>
            </div>
          </div>
          <div className="legend">
            {groups.map(([state, label, n, color]) => (
              <button key={label} onClick={() => go('matches', state || 'confirmed')}>
                <i style={{ backgroundColor: color }} />
                {label}
                <b>{num(n)}</b>
              </button>
            ))}
          </div>
        </>
      ) : (
        <Empty>Сначала запустите сверку</Empty>
      )}
    </section>
  );
}

export function Overview() {
  const { ws, api, go } = useOffice();
  const current =
    ws.reports.find(
      (r) => !r.options.start && !r.options.end && !r.options.party && !r.options.product,
    ) || ws.reports[0];
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null),
    [error, setError] = useState('');
  useEffect(() => {
    if (current)
      api<Snapshot>('/reports/' + current.id)
        .then(setSnapshot)
        .catch((e) => setError(e.message));
  }, [current?.id, api]);
  const s = current?.summary;
  const documents = ws.docs.filter((d) => !d.confirmed).length;
  const issues = issueTotal(ws);
  const review: [typeof Scale, string, number, () => void][] = [
    [FileCheck2, 'Строки с ошибками', issues, () => go('issues')],
    [ScanText, 'Документы без подтверждения', documents, () => go('documents')],
    [Scale, 'Спорные совпадения', ws.counts.ambiguous || 0, () => go('matches', 'ambiguous')],
  ];
  return (
    <div className="stack">
      <div className="metrics">
        <Tile
          title="Выручка"
          icon={WalletMinimal}
          value={s ? cash(s.net, s.currency) : '—'}
          caption={s ? 'Сверено заказов: ' + num(s.count) : 'Нет отчёта'}
        />
        <Tile
          title="Результат"
          icon={ChartNoAxesCombined}
          value={s ? cash(s.profit, s.currency) : '—'}
          caption={
            s
              ? 'Маржа ' + num(s.margin) + '% · налог ' + current.options.tax_pct + '%'
              : 'По снимку отчёта'
          }
        />
        <Tile
          title="Строки реестров"
          icon={Layers3}
          value={num(rowsTotal(ws))}
          caption={'Принято: ' + num(rowsTotal(ws) - issues) + ' · Ошибок: ' + num(issues)}
        />
        <Tile
          title="Документы"
          icon={ReceiptText}
          value={num(ws.docs.length)}
          caption={documents ? 'На проверке: ' + num(documents) : 'Без ожидающих проверок'}
        />
      </div>
      <div className="split">
        <>
          {snapshot ? (
            <Revenue snapshot={snapshot} />
          ) : (
            <section className="panel">
              <Empty>{error || 'Создайте первый отчёт, чтобы увидеть выручку'}</Empty>
            </section>
          )}
        </>
        <Ring />
      </div>
      <div className="bottom-grid">
        <section className="panel">
          <div className="section-head">
            <h2>Нужна проверка</h2>
            <span className="micro">Сейчас</span>
          </div>
          {review.map(([Icon, label, count, action]) => (
            <button className="row-cta" key={label} onClick={action}>
              <Icon />
              <span>{label}</span>
              <b>{num(count)}</b>
              <ChevronRight />
            </button>
          ))}
        </section>
        <section className="panel">
          <div className="section-head">
            <h2>Последние пакеты</h2>
            <button className="link" onClick={() => go('imports')}>
              Все <ArrowRight />
            </button>
          </div>
          {ws.batches.slice(0, 3).map((row) => (
            <div className="file-row" key={row.id}>
              <FileSpreadsheet />
              <span>{ws.files.find((f) => f.id === row.file_id)?.name}</span>
              <small>{num(row.good + row.bad)} строк</small>
              <span className="badge done">{num(row.good)} принято</span>
            </div>
          ))}
          {!ws.batches.length && <Empty>Нет обработанных файлов</Empty>}
        </section>
      </div>
      {current && (
        <small className="muted">
          Финансовые показатели по снимку {short(current.id)} от {timeLabel(current.created)}. Налог и
          маржа расчётные, без постоянных расходов.
        </small>
      )}
    </div>
  );
}

function SummaryPanel({ s }: { s: Summary }) {
  return (
    <section className="panel">
      <h2>Расчёт · {s.currency}</h2>
      <div className="statement">
        {['gross', 'refunds', 'net', 'cost', 'fee', 'tax', 'profit', 'margin'].map((key) => (
          <div key={key} className={key === 'profit' ? 'total' : ''}>
            <span>{ru.fields[key]}</span>
            <b>{key === 'margin' ? num(s[key]) + (s[key] ? '%' : '') : cash(s[key], s.currency)}</b>
          </div>
        ))}
      </div>
      <p className="muted">
        Результат = поступления − возвраты − себестоимость − комиссия − оценка налога. Постоянные расходы
        не учтены.
      </p>
    </section>
  );
}

function SnapshotSelect({ id, set }: { id: string; set: (value: string) => void }) {
  const { ws } = useOffice();
  return (
    <label>
      Снимок отчёта
      <select value={id} onChange={(e) => set(e.target.value)}>
        {ws.reports.map((r) => (
          <option key={r.id} value={r.id}>
            {timeLabel(r.created)} · {cash(r.summary.net, r.summary.currency)} · {short(r.id)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Reports() {
  const { ws, api, run, task, busy, canEdit, go, filter } = useOffice();
  const [id, setId] = useState(filter || ws.reports[0]?.id || ''),
    [snap, setSnap] = useState<Snapshot | null>(null);
  const [tab, setTab] = useState<'entries' | 'exceptions' | 'transactions'>('entries'),
    [offset, setOffset] = useState(0);
  const [diff, setDiff] = useState<Pairs | null>(null),
    [base, setBase] = useState('');
  const [options, setOptions] = useState<Pairs>({
    currency: 'RUB',
    product: '',
    party: '',
    start: '',
    end: '',
    tax_pct: '0',
    fee_mode: 'recorded',
    acquiring_pct: '0',
  });
  const [error, setError] = useState('');
  useEffect(() => {
    if (!id && ws.reports[0]) setId(ws.reports[0].id);
  }, [ws.reports, id]);
  useEffect(() => {
    if (!id) return;
    let live = true;
    setDiff(null);
    setBase('');
    setOffset(0);
    api<Snapshot>('/reports/' + id)
      .then((r) => {
        if (live) {
          setSnap(r);
          setError('');
          setOptions((o) => Object.fromEntries(Object.keys(o).map((k) => [k, r.options[k] || ''])));
        }
      })
      .catch((e) => setError(e.message));
    return () => {
      live = false;
    };
  }, [id, api]);
  const field = (key: string) => ({
    value: options[key],
    onChange: (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) =>
      setOptions({ ...options, [key]: e.target.value }),
  });
  const result = snap?.result,
    size = 25;
  const list = result?.[tab].slice(offset, offset + size) || [];
  const cols =
    tab === 'entries'
      ? ['code', 'day', 'product', 'party', 'net', 'profit']
      : tab === 'transactions'
        ? ['code', 'order', 'day', 'direction', 'amount', 'fee']
        : ['code', 'status', 'reason'];
  return (
    <div className="stack">
      <section className="panel">
        <div className="section-head">
          <h2>Параметры отчёта</h2>
          {id && <SnapshotSelect id={id} set={setId} />}
        </div>
        <fieldset className="form-grid" disabled={Boolean(id && snap?.id !== id) || !canEdit}>
          <label>
            С даты заказа
            <input type="date" {...field('start')} />
          </label>
          <label>
            По дату включительно
            <input type="date" {...field('end')} />
          </label>
          <label>
            Товар
            <select {...field('product')}>
              <option value="">Все товары</option>
              {ws.options.products.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Контрагент
            <select {...field('party')}>
              <option value="">Все</option>
              {ws.options.parties.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label>
            Валюта
            <select {...field('currency')}>
              {ws.currencies.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            Налог, % · оценка
            <input type="number" min={0} max={100} step={0.01} {...field('tax_pct')} />
          </label>
          <label>
            Комиссия
            <select {...field('fee_mode')}>
              <option value="recorded">Из банковских строк</option>
              <option value="scenario">Заменить ставкой</option>
            </select>
          </label>
          {options.fee_mode === 'scenario' && (
            <label>
              Эквайринг, %
              <input type="number" min={0} max={100} step={0.01} {...field('acquiring_pct')} />
            </label>
          )}
          {canEdit && (
            <button
              className="primary"
              disabled={busy}
              onClick={() =>
                run(async () => {
                  const job = await task('/reports', {
                    ...options,
                    start: options.start || null,
                    end: options.end || null,
                  });
                  setId(job.result.report);
                }, 'Отчёт сформирован')
              }
            >
              Сформировать
            </button>
          )}
        </fieldset>
        <p className="muted">
          Параметры применятся после формирования. Валюты не смешиваются. Оценка налога считается от
          выручки после возвратов, эквайринг заменяет комиссию банка.
        </p>
      </section>
      {result && snap ? (
        <>
          <div className="bottom-grid">
            <SummaryPanel s={result.summary} />
            <section className="panel">
              <div className="section-head">
                <h2>Снимок {short(snap.id)}</h2>
                {canEdit && (
                  <button className="primary" onClick={() => go('exports', snap.id)}>
                    Экспорт <ArrowRight />
                  </button>
                )}
              </div>
              <p>
                Заказов: {result.summary.count} · Исключений: {result.summary.exceptions} · налог{' '}
                {snap.options.tax_pct}%
              </p>
              <small>Версия правил {snap.inputs.rules} · SHA-256</small>
              <p className="hash">{snap.inputs.result_hash}</p>
              <label>
                Сравнить с другим снимком
                <select
                  value={base}
                  onChange={(e) => {
                    setBase(e.target.value);
                    setDiff(null);
                  }}
                >
                  <option value="">Выберите базу сравнения</option>
                  {ws.reports
                    .filter((r) => r.id !== id)
                    .map((r) => (
                      <option key={r.id} value={r.id}>
                        {timeLabel(r.created)} · {cash(r.summary.net, r.summary.currency)} ·{' '}
                        {short(r.id)}
                      </option>
                    ))}
                </select>
              </label>
              <button
                className="secondary"
                disabled={!base || busy}
                onClick={() =>
                  run(async () => setDiff(await api<Pairs>('/reports/' + base + '/compare/' + id)))
                }
              >
                Сравнить
              </button>
              {diff && (
                <p className="callout">
                  Выбранный минус база: выручка {cash(diff.net, result.summary.currency)}, результат{' '}
                  {cash(diff.profit, result.summary.currency)}, заказов {diff.count}.
                </p>
              )}
            </section>
          </div>
          <section className="panel flush">
            <div className="tabs">
              {(['entries', 'transactions', 'exceptions'] as const).map((k, i) => (
                <button
                  key={k}
                  aria-pressed={tab === k}
                  onClick={() => {
                    setTab(k);
                    setOffset(0);
                  }}
                >
                  {['Заказы', 'Операции', 'Исключения'][i]} · {result[k].length}
                </button>
              ))}
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {cols.map((k) => (
                      <th key={k}>{ru.fields[k]}</th>
                    ))}
                    <th>Источник</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((r) => (
                    <tr key={r.id}>
                      {cols.map((k) => (
                        <td key={k}>
                          {k === 'status' ? (
                            <Badge value={r[k]} />
                          ) : k === 'direction' ? (
                            ru.fields[r[k]]
                          ) : (
                            r[k]
                          )}
                        </td>
                      ))}
                      <td>
                        <Origin id={r.id} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!list.length && <Empty>Нет строк по выбранному фильтру</Empty>}
            <Paginator n={list.length} size={size} offset={offset} set={setOffset} />
          </section>
        </>
      ) : (
        <Empty>{error || 'Создайте снимок отчёта'}</Empty>
      )}
    </div>
  );
}

type Sheet = { title: string; range: string; cells: string[][]; confirmation: string; mode: string };
export function Exports() {
  const { ws, canEdit, admin, busy, task, api, run, filter, notice } = useOffice();
  const [picked, setId] = useState(filter),
    [sheet, setSheet] = useState<Sheet | null>(null);
  const [confirm, setConfirm] = useState(''),
    [file, setFile] = useState<Pairs | null>(null);
  const id = picked || ws.reports[0]?.id || '';
  function send(format: string) {
    run(async () => {
      const job = await task('/exports', { report: id || null, format });
      setFile(job.result);
    }, 'Выгрузка готова');
  }
  if (!canEdit) return <Empty>Для экспорта войдите как оператор или контролёр.</Empty>;
  return (
    <div className="stack">
      {id && (
        <section className="panel">
          <SnapshotSelect
            id={id}
            set={(next) => {
              setId(next);
              setFile(null);
            }}
          />
        </section>
      )}
      <div className="export-grid">
        {[
          ['xlsx', 'Отчёт Excel', 'Итоги, заказы, операции, исключения и источники.'],
          ['csv', 'Заказы CSV', 'Подтверждённые заказы в UTF-8 с разделителем «;».'],
          [
            'registry',
            'Прайс Excel',
            'Весь текущий каталог и непринятые строки со ссылками на источник.',
          ],
        ].map(([format, label, text]) => (
          <section className="panel export" key={format}>
            <FileSpreadsheet />
            <h2>{label}</h2>
            <p>{text}</p>
            <button
              className="secondary"
              disabled={busy || (!id && format !== 'registry')}
              onClick={() => send(format)}
            >
              Подготовить {format === 'csv' ? 'CSV' : 'XLSX'}
            </button>
          </section>
        ))}
      </div>
      {file && (
        <section className="panel ready">
          <CheckCircle2 />
          <div>
            <h3>Файл готов</h3>
            <span className="hash">{file.sha256}</span>
          </div>
          <a className="primary" href={'/exports/' + file.file} download>
            <ArrowDownToLine />
            Скачать {file.file.split('.').at(-1)?.toUpperCase()}
          </a>
        </section>
      )}
      <section className="panel">
        <div className="section-head">
          <h2>Google Sheets</h2>
          <span className="demo-mark">{ws.sheets}</span>
        </div>
        <p>
          {ws.sheets === 'Simulator'
            ? 'Пробная запись и сверка выполняются в локальной базе. Данные не покидают компьютер.'
            : 'Доступна только выделенная тестовая таблица. Существующие листы не перезаписываются.'}
        </p>
        <button
          className="secondary"
          disabled={!id || busy}
          onClick={() =>
            run(async () => {
              setConfirm('');
              setSheet(await api<Sheet>('/sheets/preview', { report: id }));
            })
          }
        >
          Предпросмотр Sheets
        </button>
      </section>
      {sheet && (
        <Modal title={'Пробный просмотр · ' + sheet.mode} close={() => setSheet(null)}>
          <p className="hash">
            {sheet.title} ! {sheet.range}
          </p>
          <div className="scroll">
            <table>
              <tbody>
                {sheet.cells.slice(1, 12).map((row) => (
                  <tr key={row[0]}>
                    <td>{row[0]}</td>
                    <td>{row[1]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {admin && (
            <>
              <label>
                Для подтверждения введите {sheet.confirmation}
                <input value={confirm} onChange={(e) => setConfirm(e.target.value)} />
              </label>
              <button
                className="primary"
                disabled={busy || confirm !== sheet.confirmation}
                onClick={() =>
                  run(async () => {
                    const result = await api<{ verified: boolean }>('/sheets/commit', {
                      report: id,
                      confirmation: confirm,
                    });
                    if (result.verified) {
                      setSheet(null);
                      notice('Диапазон прочитан обратно, значения совпали');
                    }
                  })
                }
              >
                {sheet.mode === 'Simulator' ? 'Проверить в симуляторе' : 'Записать в тестовую таблицу'}
              </button>
            </>
          )}
        </Modal>
      )}
    </div>
  );
}
