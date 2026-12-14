'use client';
import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Maximize2,
  Minimize2,
  RefreshCw,
  Save,
  Search,
} from 'lucide-react';
import {
  Badge,
  cash,
  Empty,
  History,
  Modal,
  num,
  Origin,
  Pairs,
  Paginator,
  Review,
  ru,
  useOffice,
} from './domain';

type Extracted = {
  value: string;
  page: number | null;
  bbox: number[] | null;
  confidence: number;
  uncertain: boolean;
  manual?: boolean;
};
type Document = {
  id: string;
  name: string;
  pages: number;
  version: number;
  engine: string;
  fields: Record<string, Extracted>;
  confirmed: boolean;
  reviews: Review[];
};

export function Documents() {
  const { ws, api, run, canEdit, busy, filter } = useOffice();
  const docs = ws.docs;
  const [chosen, setChosen] = useState(filter),
    [doc, setDoc] = useState<Document | null>(null),
    [error, setError] = useState('');
  const [values, setValues] = useState<Pairs>({}),
    [field, setField] = useState(''),
    [page, setPage] = useState(1),
    [zoom, setZoom] = useState(false);
  const [confirm, setConfirm] = useState(false),
    [reason, setReason] = useState(''),
    [nonce, setNonce] = useState(0);
  const [category, setCategory] = useState('');
  const list = docs.filter((d) => !category || (category === 'open' ? !d.confirmed : d.confirmed));
  const id = chosen || list[0]?.id;
  const dirty = doc && Object.keys(values).some((k) => values[k] !== doc.fields[k]?.value);
  function discard() {
    return !dirty || window.confirm('Оставить несохранённые исправления? Изменения будут потеряны.');
  }
  useEffect(() => {
    if (!id) {
      setDoc(null);
      return;
    }
    let active = true;
    api<Document>('/documents/' + id)
      .then((r) => {
        if (!active) return;
        setChosen(id);
        setDoc(r);
        setError('');
        setPage(1);
        setField('');
        setReason('');
        setZoom(false);
        setValues(Object.fromEntries(Object.entries(r.fields).map(([k, v]) => [k, v.value])));
      })
      .catch((e) => setError(e.message));
    return () => {
      active = false;
    };
  }, [id, api, nonce]);
  const bbox = doc && field && doc.fields[field]?.page === page ? doc.fields[field].bbox : null;
  function save(final: boolean) {
    if (!doc) return;
    run(
      async () => {
        await api('/documents/' + id + '/review', {
          values,
          version: doc.version,
          confirm: final,
          reason: reason.trim() || (final ? 'Проверено по оригиналу' : 'Черновик оператора'),
        });
        setConfirm(false);
        setNonce((n) => n + 1);
        if (final && category === 'open') setCategory('');
      },
      final ? 'Поля подтверждены' : 'Черновик сохранён',
    );
  }
  const warnings = doc ? Object.values(doc.fields).filter((f) => f.uncertain).length : 0;
  return (
    <div className="stack">
      <section className="panel pick-doc">
        <label>
          Состояние
          <select
            value={category}
            onChange={(e) => {
              if (discard()) {
                setCategory(e.target.value);
                setChosen('');
              }
            }}
          >
            <option value="">Все документы · {docs.length}</option>
            <option value="open">На проверке</option>
            <option value="confirmed">Подтверждены</option>
          </select>
        </label>
        <label>
          Документ
          <select
            value={id || ''}
            onChange={(e) => {
              if (discard()) setChosen(e.target.value);
            }}
          >
            {list.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} · {d.confirmed ? 'Проверен' : 'На проверке'}
              </option>
            ))}
          </select>
        </label>
        {doc && (
          <span className="engine">
            {doc.engine === 'text'
              ? 'Текстовый слой PDF'
              : 'OCR · ' + doc.engine.replace('tesseract:', 'Tesseract ')}
          </span>
        )}
      </section>
      {error && <div className="warning">{error}</div>}
      {doc ? (
        <div className="doc-grid">
          <section className="panel flush preview">
            <div className="bar-head">
              <h3>{doc.name}</h3>
              <div className="actions">
                {doc.pages > 1 && (
                  <button
                    className="icon"
                    onClick={() => setPage(page - 1)}
                    disabled={page <= 1}
                    aria-label="Предыдущая страница"
                  >
                    <ChevronLeft />
                  </button>
                )}
                <span>
                  Стр. {page} / {doc.pages}
                </span>
                {doc.pages > 1 && (
                  <button
                    className="icon"
                    onClick={() => setPage(page + 1)}
                    disabled={page >= doc.pages}
                    aria-label="Следующая страница"
                  >
                    <ChevronRight />
                  </button>
                )}
                <button
                  className="icon"
                  aria-label={zoom ? 'Уменьшить' : 'Увеличить'}
                  onClick={() => setZoom(!zoom)}
                >
                  {zoom ? <Minimize2 /> : <Maximize2 />}
                </button>
              </div>
            </div>
            <div className="paper-view">
              <div className={'paper ' + (zoom ? 'zoomed' : '')}>
                <img
                  key={doc.id + page}
                  src={'/documents/' + doc.id + '/pages/' + page}
                  alt={'Страница ' + page + ' документа ' + doc.name}
                />
                {bbox && (
                  <i
                    style={{
                      left: bbox[0] * 100 + '%',
                      top: bbox[1] * 100 + '%',
                      width: (bbox[2] - bbox[0]) * 100 + '%',
                      height: (bbox[3] - bbox[1]) * 100 + '%',
                    }}
                  />
                )}
              </div>
            </div>
          </section>
          <section className="panel fields">
            <div className="section-head">
              <h2>Поля счёта</h2>
              <span className={'badge ' + (doc.confirmed ? 'done' : 'partial')}>
                {doc.confirmed ? 'Подтверждено' : 'На проверке'}
              </span>
            </div>
            {warnings > 0 && !doc.confirmed && (
              <div className="warning">
                <CircleAlert />
                Проверьте выделенные поля по оригиналу: {warnings}
              </div>
            )}
            <div className="cols">
              {Object.entries(doc.fields).map(([k, v]) => {
                const control = {
                  value: values[k] || '',
                  readOnly: !canEdit,
                  'aria-label': ru.fields[k],
                  onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
                    setValues({ ...values, [k]: e.target.value }),
                  onFocus: () => {
                    setField(k);
                    if (v.page) setPage(v.page);
                  },
                  placeholder: 'Не распознано',
                };
                return (
                  <label
                    key={k}
                    className={
                      (v.uncertain && !doc.confirmed ? 'uncertain ' : '') +
                      (['items', 'party'].includes(k) ? 'full' : '')
                    }
                  >
                    <span>
                      {ru.fields[k]}
                      <small>
                        {v.manual
                          ? 'Вручную'
                          : v.page
                            ? 'стр. ' +
                              v.page +
                              ' · ' +
                              (v.bbox ? Math.round(v.confidence * 100) + '%' : 'текст')
                            : 'Нет значения'}
                      </small>
                    </span>
                    {k === 'items' ? <textarea {...control} rows={2} /> : <input {...control} />}
                  </label>
                );
              })}
            </div>
            {canEdit && (
              <>
                <label>
                  Комментарий к проверке
                  <input
                    placeholder="Например, уточнена сумма"
                    maxLength={180}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
                <div className="actions">
                  <button className="secondary" disabled={busy || !dirty} onClick={() => save(false)}>
                    <Save />
                    Черновик
                  </button>
                  <button
                    className="primary"
                    disabled={
                      busy || Object.values(values).some((v) => !v.trim()) || (doc.confirmed && !dirty)
                    }
                    onClick={() => setConfirm(true)}
                  >
                    <Check />
                    Подтвердить
                  </button>
                </div>
              </>
            )}
            <p className="muted">
              Уверенность OCR относится к строке, не к юридической корректности счёта. Выберите поле,
              чтобы увидеть его на скане.
            </p>
            <History items={doc.reviews} />
          </section>
        </div>
      ) : (
        <Empty>{list.length ? 'Открываем документ…' : 'Нет документов в этом разделе'}</Empty>
      )}
      {confirm && (
        <Modal title="Подтвердить извлечённые поля?" close={() => setConfirm(false)}>
          <p>
            {values.number} · {values.party} · {cash(values.amount, values.currency)}
          </p>
          <p>
            Проверьте данные по изображению. Это действие сохраняет запись в журнале, но не создаёт
            платёж.
          </p>
          <button className="primary" disabled={busy} onClick={() => save(true)}>
            Данные проверены
          </button>
        </Modal>
      )}
    </div>
  );
}

type Match = {
  id: string;
  state: string;
  code: string;
  day: string;
  party: string;
  product: string;
  amount: number;
  paid: number | null;
  refunds: number | null;
  currency: string;
  reason: string;
  version: number;
  tx_ids: string[];
};
type Detail = Match & { order: Pairs; transactions: Pairs[]; free: Pairs[]; reviews: Review[] };

export function Matches() {
  const { ws, run, task, api, busy, canEdit, admin, filter } = useOffice();
  const [state, setState] = useState(filter),
    [query, setQuery] = useState(''),
    [offset, setOffset] = useState(0);
  const [rows, setRows] = useState<Match[]>([]),
    [detail, setDetail] = useState<Detail | null>(null),
    [error, setError] = useState('');
  const [txs, setTxs] = useState<string[]>([]),
    [reason, setReason] = useState(''),
    [choice, setChoice] = useState('');
  const [nonce, load] = useState(0);
  const size = 30;
  const count = Object.values(ws.counts).reduce((a, b) => a + b, 0);
  const states = [
    '',
    ...(state === 'confirmed' ? ['confirmed'] : []),
    'matched',
    'partial',
    'ambiguous',
    'unmatched',
    ...['manual', 'rejected'].filter((k) => ws.counts[k]),
  ];
  useEffect(() => {
    let active = true;
    const t = setTimeout(
      () =>
        api<Match[]>(
          '/matches?state=' +
            state +
            '&offset=' +
            offset +
            '&limit=' +
            size +
            '&query=' +
            encodeURIComponent(query),
        )
          .then((r) => {
            if (active) {
              setRows(r);
              setError('');
            }
          })
          .catch((e) => setError(e.message)),
      150,
    );
    return () => {
      clearTimeout(t);
      active = false;
    };
  }, [api, state, offset, query, count, nonce]);
  function open(id: string) {
    run(async () => {
      const data = await api<Detail>('/matches/' + id);
      setDetail(data);
      setTxs(data.tx_ids);
      setReason('');
      setChoice('');
    });
  }
  const all = detail
    ? [...new Map([...detail.transactions, ...detail.free].map((t) => [t.id, t])).values()]
    : [];
  function decide(reject: boolean) {
    if (!detail) return;
    if (
      !window.confirm(
        reject
          ? 'Исключить заказ из расчёта и освободить операции?'
          : 'Закрепить выбранные операции за заказом?',
      )
    )
      return;
    run(async () => {
      await api('/matches/' + detail.id + '/approve', {
        version: detail.version,
        tx_ids: txs,
        reject,
        reason,
      });
      load((n) => n + 1);
      setDetail(null);
    }, 'Решение записано. Сформируйте новый снимок отчёта.');
  }
  return (
    <div className="stack">
      <div className="toolbar">
        <label className="find">
          <Search />
          <input
            aria-label="Найти по номеру"
            placeholder="Номер заказа"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setOffset(0);
            }}
          />
        </label>
        {canEdit && (
          <button
            className="primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await task('/reconciliations', {});
                load((n) => n + 1);
              }, 'Сверка обновлена')
            }
          >
            <RefreshCw />
            Сверить заново
          </button>
        )}
      </div>
      <section className="panel flush">
        <div className="tabs">
          {states.map((k) => (
            <button
              key={k}
              aria-pressed={state === k}
              onClick={() => {
                setState(k);
                setOffset(0);
              }}
            >
              {k === 'confirmed' ? 'Зачтены' : k ? ru.states[k] : 'Все'} ·{' '}
              {k === 'confirmed'
                ? (ws.counts.matched || 0) + (ws.counts.manual || 0)
                : k
                  ? ws.counts[k] || 0
                  : count}
            </button>
          ))}
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Заказ</th>
                <th>Дата</th>
                <th>Контрагент</th>
                <th>К оплате</th>
                <th>Поступило</th>
                <th>Статус</th>
                <th>Источник</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <button className="link" onClick={() => open(row.id)}>
                      {row.code}
                      <ArrowRight />
                    </button>
                  </td>
                  <td>{row.day}</td>
                  <td>{row.party}</td>
                  <td>{cash(row.amount, row.currency)}</td>
                  <td>
                    {cash(row.paid, row.currency)}
                    {Boolean(row.refunds) && <small>В т. ч. возврат {num(row.refunds)}</small>}
                  </td>
                  <td>
                    <Badge value={row.state} />
                  </td>
                  <td>
                    <Origin id={row.id} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && <Empty>{error || 'Нет заказов по этому условию'}</Empty>}
        <Paginator offset={offset} size={size} n={rows.length} set={setOffset} />
      </section>
      <p className="muted">
        Откройте номер заказа, чтобы проверить операции. В отчёт попадают только сверенные и
        подтверждённые платежи. Частичная оплата не считается выручкой.
      </p>
      {detail && (
        <Modal title={'Заказ ' + detail.order.code} close={() => setDetail(null)}>
          <div className="section-head">
            <h3>
              {detail.order.party} · {cash(detail.order.amount, detail.order.currency)}
            </h3>
            <Badge value={detail.state} />
          </div>
          <p>
            {detail.order.product} · {detail.order.day} · <Origin id={detail.id} />
          </p>
          <div className="callout">{detail.reason}</div>
          <h4>Банковские операции</h4>
          {all
            .filter((t) => detail.tx_ids.includes(t.id) || txs.includes(t.id))
            .map((t) => (
              <div className="transfer" key={t.id}>
                <label className="tick">
                  <input
                    type="checkbox"
                    disabled={!admin}
                    checked={txs.includes(t.id)}
                    onChange={(e) =>
                      setTxs(e.target.checked ? [...txs, t.id] : txs.filter((id) => id !== t.id))
                    }
                  />
                  {t.code} · {t.day} · {ru.fields[t.direction]} {cash(t.amount, t.currency)}
                </label>
                <Origin id={t.id} />
              </div>
            ))}
          {!txs.length && <p>Нет выбранных операций</p>}
          {admin && (
            <>
              <label>
                Добавить свободную операцию
                <select
                  value={choice}
                  onChange={(e) => {
                    if (e.target.value) setTxs([...txs, e.target.value]);
                    setChoice('');
                  }}
                >
                  <option value="">Выберите операцию</option>
                  {detail.free
                    .filter((t) => !txs.includes(t.id))
                    .map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.code} · {t.reference} · {cash(t.amount, t.currency)}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                Основание решения
                <input
                  maxLength={180}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="Почему допустимо расхождение?"
                />
              </label>
              <div className="actions">
                <button
                  className="primary"
                  disabled={!reason.trim() || !txs.length || busy}
                  onClick={() => decide(false)}
                >
                  Подтвердить связь
                </button>
                <button
                  className="secondary"
                  disabled={!reason.trim() || busy}
                  onClick={() => decide(true)}
                >
                  Исключить заказ
                </button>
              </div>
            </>
          )}
          <History items={detail.reviews} />
        </Modal>
      )}
    </div>
  );
}
