'use client';
import React, { useEffect, useState } from 'react';
import { ArrowDownToLine, ArrowRight, ArrowUpRight, CheckCircle2, FileSpreadsheet } from 'lucide-react';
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

function Reconciliation() {
  const { ws, go } = useOffice();
  const total = Object.values(ws.counts).reduce((a, b) => a + b, 0);
  const matched = (ws.counts.matched || 0) + (ws.counts.manual || 0);
  const groups: [string, string, number][] = [
    ['confirmed', 'Сверено', matched],
    ['partial', 'Частично', ws.counts.partial || 0],
    ['ambiguous', 'Спорные', ws.counts.ambiguous || 0],
    ['unmatched', 'Без оплаты', ws.counts.unmatched || 0],
  ];
  if (ws.counts.review) groups.push(['review', 'Повторная проверка', ws.counts.review]);
  if (ws.counts.rejected) groups.push(['rejected', 'Отклонено', ws.counts.rejected]);
  return (
    <section className="panel flush reconcile">
      <div className="bar-head">
        <h2>Сверка заказов</h2>
        <button className="link" onClick={() => go('matches')}>
          Реестр <ArrowUpRight />
        </button>
      </div>
      {total ? (
        <>
          <div className="reconciliation-progress">
            <div>
              <label htmlFor="reconcile-meter">Сверено из {num(total)}</label>
              <strong>{num((100 * matched) / total)}%</strong>
            </div>
            <progress id="reconcile-meter" value={matched} max={total} />
          </div>
          <table aria-label="Статусы сверки">
            <tbody>
              {groups.map(([state, label, n]) => (
                <tr key={state}>
                  <th scope="row">
                    <button className="link reconcile-link" onClick={() => go('matches', state)}>
                      <i className={'state-light ' + state} />
                      {label}
                    </button>
                  </th>
                  <td className="number">{num(n)}</td>
                </tr>
              ))}
            </tbody>
          </table>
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
  const tasks: [string, string, number, () => void][] = [
    ['Импорт', 'Строки с ошибками', issues, () => go('issues')],
    ['Счета', 'Документы без подтверждения', documents, () => go('documents')],
    ['Платежи', 'Спорные совпадения', ws.counts.ambiguous || 0, () => go('matches', 'ambiguous')],
  ];
  const facts = [
    [
      'Выручка',
      s ? cash(s.net, s.currency) : '—',
      s ? 'Сверено заказов: ' + num(s.count) : 'Нет отчёта',
    ],
    [
      'Результат',
      s ? cash(s.profit, s.currency) : '—',
      s ? 'Маржа ' + num(s.margin) + '% · налог ' + current.options.tax_pct + '%' : 'По снимку отчёта',
    ],
    [
      'Строки реестров',
      num(rowsTotal(ws)),
      'Принято ' + num(rowsTotal(ws) - issues) + ' · Ошибок ' + num(issues),
    ],
    ['Документы', num(ws.docs.length), documents ? 'На проверке: ' + num(documents) : 'Нет ожидающих'],
  ];
  if (ws.counts.review)
    tasks.unshift(['Платежи', 'Повторная проверка', ws.counts.review, () => go('matches', 'review')]);
  return (
    <div className="stack overview">
      <section className="panel flush">
        <div className="bar-head">
          <h2>Сводка</h2>
          {current && (
            <span className="micro">
              Снимок <code>{short(current.id)}</code> · {timeLabel(current.created)}
            </span>
          )}
        </div>
        <dl className="overview-sheet">
          {facts.map(([name, value, hint]) => (
            <div className="metric" key={name}>
              <dt>{name}</dt>
              <dd>
                <strong>{value}</strong>
                <small>{hint}</small>
              </dd>
            </div>
          ))}
        </dl>
      </section>
      <div className="split">
        <section className="panel flush queue">
          <div className="bar-head">
            <h2>Требуют проверки</h2>
            <span className="micro">Текущие данные</span>
          </div>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>Раздел</th>
                  <th>Что проверить</th>
                  <th className="number">Записей</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map(([area, label, n, action]) => (
                  <tr key={area}>
                    <td>{area}</td>
                    <td>
                      <button className="link" onClick={action}>
                        {label}
                        <ArrowRight />
                      </button>
                    </td>
                    <td className={'number ' + (n ? 'issue' : '')}>{num(n)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <Reconciliation />
      </div>
      {snapshot ? (
        <Revenue snapshot={snapshot} />
      ) : (
        <section className="panel">
          <Empty>{error || 'Создайте отчёт для графика выручки'}</Empty>
        </section>
      )}
      <section className="panel flush">
        <div className="bar-head">
          <h2>Последние пакеты</h2>
          <button className="link" onClick={() => go('imports')}>
            Импорт <ArrowUpRight />
          </button>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Файл</th>
                <th>Реестр</th>
                <th>Обработан</th>
                <th className="number">Строк</th>
                <th className="number">Принято</th>
                <th className="number">Исключений</th>
              </tr>
            </thead>
            <tbody>
              {ws.batches.slice(0, 4).map((row) => (
                <tr key={row.id}>
                  <td>{ws.files.find((f) => f.id === row.file_id)?.name}</td>
                  <td>{ru.types[row.kind]}</td>
                  <td>{timeLabel(row.created)}</td>
                  <td className="number">{num(row.good + row.bad)}</td>
                  <td className="number">{num(row.good)}</td>
                  <td className={'number ' + (row.bad ? 'issue' : '')}>{num(row.bad)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!ws.batches.length && <Empty>Нет обработанных файлов</Empty>}
      </section>
      {current && (
        <small className="muted">Налог и маржа расчётные. Постоянные расходы не включены.</small>
      )}
    </div>
  );
}
function SummaryPanel({ s }: { s: Summary }) {
  return (
    <section className="panel flush">
      <div className="bar-head">
        <h2>Финансовый итог</h2>
        <span className="micro">{s.currency}</span>
      </div>
      <table aria-label="Финансовый расчёт" className="statement">
        <tbody>
          {['gross', 'refunds', 'net', 'cost', 'fee', 'tax', 'profit', 'margin'].map((key) => (
            <tr key={key} className={key === 'profit' ? 'total' : key === 'net' ? 'subtotal' : ''}>
              <th scope="row">{ru.fields[key]}</th>
              <td className="number">
                {key === 'margin' ? num(s[key]) + (s[key] ? '%' : '') : cash(s[key], s.currency)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="panel-foot">
        Результат = поступления − возвраты − себестоимость − комиссия − оценка налога.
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

type ChangeSet = {
  base: string;
  target: string;
  totals: Pairs;
  settings: string[];
  changed: number;
  offset: number;
  rows: {
    id: string;
    code: string;
    before: string;
    after: string;
    delta: Pairs;
    added: string[];
    removed: string[];
  }[];
};
const settingLabels: Pairs = {
  start: 'начало периода',
  end: 'конец периода',
  product: 'товар',
  party: 'контрагент',
  tax_pct: 'налог',
  fee_mode: 'вид комиссии',
  acquiring_pct: 'ставка эквайринга',
};
function ChangePanel({
  diff,
  currency,
  turn,
}: {
  diff: ChangeSet;
  currency: string;
  turn: (offset: number) => void;
}) {
  const { busy } = useOffice();
  const status = (state: string) => (state === 'outside' ? 'Вне снимка' : ru.states[state] || state);
  return (
    <section className="panel flush" aria-label="Изменения по заказам">
      <div className="bar-head">
        <h2>Что изменилось по заказам</h2>
        <span className="micro">База → выбранный · {diff.changed}</span>
      </div>
      {diff.settings.length > 0 && (
        <p className="callout">
          Разные параметры: {diff.settings.map((key) => settingLabels[key] || key).join(', ')}. Разница
          может быть связана с отбором или расчётом, а не с новой оплатой.
        </p>
      )}
      {diff.changed === 0 ? (
        <Empty>Состав и суммы заказов не изменились</Empty>
      ) : (
        <>
          <div className="scroll">
            <table aria-label="Причины изменения результата">
              <thead>
                <tr>
                  <th>Заказ</th>
                  <th>Статус и операции в отчёте</th>
                  <th className="number">Δ выручки</th>
                  <th className="number">Δ результата</th>
                  <th>Строка</th>
                </tr>
              </thead>
              <tbody>
                {diff.rows.map((row) => (
                  <tr key={row.code}>
                    <td>{row.code}</td>
                    <td>
                      {row.before === row.after
                        ? status(row.after)
                        : status(row.before) + ' → ' + status(row.after)}
                      {row.added.length > 0 && <div>Добавлено: {row.added.join(', ')}</div>}
                      {row.removed.length > 0 && <div>Исключено: {row.removed.join(', ')}</div>}
                      <details>
                        <summary>Расчёт</summary>
                        {['gross', 'refunds', 'cost', 'fee', 'tax'].map((k) => (
                          <div key={k}>
                            {ru.fields[k]}: {cash(row.delta[k], currency)}
                          </div>
                        ))}
                      </details>
                    </td>
                    <td className="number">{cash(row.delta.net, currency)}</td>
                    <td className="number">{cash(row.delta.profit, currency)}</td>
                    <td>
                      <Origin id={row.id} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {diff.changed > 20 && (
            <div className="pager">
              <button
                className="secondary"
                disabled={busy || diff.offset === 0}
                onClick={() => turn(diff.offset - 20)}
              >
                Назад
              </button>
              {diff.offset + 1}–{diff.offset + diff.rows.length} из {diff.changed}
              <button
                className="secondary"
                disabled={busy || diff.offset + diff.rows.length >= diff.changed}
                onClick={() => turn(diff.offset + 20)}
              >
                Дальше
              </button>
            </div>
          )}
          <p className="panel-foot">
            Сначала самые большие изменения результата. Операции исключены из расчёта, а не удалены из
            банка.
          </p>
        </>
      )}
    </section>
  );
}

export function Reports() {
  const { ws, api, run, task, busy, canEdit, go, filter } = useOffice();
  const [id, setId] = useState(filter || ws.reports[0]?.id || ''),
    [snap, setSnap] = useState<Snapshot | null>(null);
  const [tab, setTab] = useState<'entries' | 'exceptions' | 'transactions'>('entries'),
    [offset, setOffset] = useState(0);
  const [comparison, setDiff] = useState<ChangeSet | null>(null),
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
  const diff = comparison?.base === base && comparison.target === id ? comparison : null;
  const compare = (offset = 0) =>
    run(async () =>
      setDiff(await api<ChangeSet>('/reports/' + base + '/changes/' + id + '?offset=' + offset)),
    );
  const field = (key: string) => ({
    value: options[key],
    onChange: (e: React.ChangeEvent<HTMLSelectElement | HTMLInputElement>) =>
      setOptions({ ...options, [key]: e.target.value }),
  });
  const result = snap?.id === id ? snap.result : undefined,
    size = 25;
  const list = result?.[tab].slice(offset, offset + size) || [];
  const cols =
    tab === 'entries'
      ? ['code', 'day', 'product', 'party', 'net', 'profit']
      : tab === 'transactions'
        ? ['code', 'order', 'day', 'direction', 'amount', 'fee']
        : ['code', 'status', 'reason'];
  const moneyFields = ['net', 'profit', 'amount', 'fee'];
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
          <div className="bottom-grid report-grid">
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
              <button className="secondary" disabled={!base || busy} onClick={() => compare()}>
                Сравнить
              </button>
              {diff && (
                <p className="callout">
                  Выбранный минус база: выручка {cash(diff.totals.net, result.summary.currency)},
                  результат {cash(diff.totals.profit, result.summary.currency)}, заказов{' '}
                  {diff.totals.count}.
                </p>
              )}
            </section>
          </div>
          {diff && <ChangePanel diff={diff} currency={result.summary.currency} turn={compare} />}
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
                      <th key={k} className={moneyFields.includes(k) ? 'number' : undefined}>
                        {ru.fields[k]}
                      </th>
                    ))}
                    <th>Источник</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((r) => (
                    <tr key={r.id}>
                      {cols.map((k) => (
                        <td key={k} className={moneyFields.includes(k) ? 'number' : undefined}>
                          {k === 'status' ? (
                            <Badge value={r[k]} />
                          ) : k === 'direction' ? (
                            ru.fields[r[k]]
                          ) : moneyFields.includes(k) ? (
                            cash(r[k], result.summary.currency)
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
      <div className="panel flush export-list">
        {[
          ['xlsx', 'Отчёт Excel', 'Итоги, заказы, операции, исключения и источники.'],
          ['csv', 'Заказы CSV', 'Подтверждённые заказы в UTF-8 с разделителем «;».'],
          [
            'registry',
            'Прайс Excel',
            'Весь текущий каталог и непринятые строки со ссылками на источник.',
          ],
        ].map(([format, label, text]) => (
          <section className="export" key={format}>
            <FileSpreadsheet />
            <div>
              <h2>{label}</h2>
              <p>{text}</p>
            </div>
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
