'use client';
import React, { createContext, useContext, useEffect, useRef } from 'react';
import { ArrowLeft, ArrowRight, FileSearch, Inbox, X } from 'lucide-react';

export type Role = 'operator' | 'viewer' | 'admin';
export type Session = { role: Role; csrf: string; demo: boolean };
export type Page =
  | 'home'
  | 'imports'
  | 'mapping'
  | 'issues'
  | 'documents'
  | 'matches'
  | 'reports'
  | 'exports'
  | 'jobs';
export type Pairs = Record<string, string>;
export type BlobInfo = { id: string; name: string; size: number; created: string; ext: string };
export type Profile = { kind: string; header: number; sheet: string; mapping: Pairs };
export type Batch = {
  id: string;
  file_id: string;
  profile: Profile;
  kind: string;
  good: number;
  bad: number;
  created: string;
};
export type Summary = Pairs & { currency: string; count: number; exceptions: number };
export type Report = { id: string; created: string; options: Pairs; summary: Summary };
export type Snapshot = {
  id: string;
  created: string;
  options: Pairs;
  inputs: { result_hash: string; rules: string };
  result: { summary: Summary; entries: Pairs[]; exceptions: Pairs[]; transactions: Pairs[] };
};
export type Job = {
  id: string;
  state: string;
  kind: string;
  progress: number;
  error?: string;
  actor: string;
  created: string;
  result: Pairs;
};
export type Workspace = {
  kinds: Record<string, number>;
  counts: Record<string, number>;
  batches: Batch[];
  profiles: { id: string; name: string; version: number; config: Profile }[];
  files: BlobInfo[];
  docs: { id: string; name: string; engine: string; confirmed: boolean }[];
  jobs: Job[];
  events: { id: string; event: string; actor: string; at: string; target: string }[];
  reports: Report[];
  options: { products: string[]; parties: string[] };
  currencies: string[];
  sheets: string;
  watch: number;
};
export type Review = { actor: string; at: string; reason: string; before: Pairs; after: Pairs };
export type SourceData = {
  row: { raw: Pairs; sheet: string; line: number };
  file: BlobInfo;
  batch: Batch;
  normalized: Pairs | null;
  reviews: Review[];
};
export type AppContext = {
  ws: Workspace;
  session: Session;
  canEdit: boolean;
  admin: boolean;
  busy: boolean;
  file: string;
  selectFile: (id: string) => void;
  go: (tab: Page, filter?: string) => void;
  filter: string;
  api: <T = unknown>(path: string, body?: unknown, method?: string) => Promise<T>;
  run: (fn: () => Promise<void>, message?: string) => void;
  notice: (message: string) => void;
  source: (key: string) => void;
  task: (path: string, body: unknown) => Promise<Job>;
  refresh: () => Promise<void>;
};
export const Work = createContext<AppContext | null>(null);
export function useOffice() {
  const ctx = useContext(Work);
  if (!ctx) throw Error('Workspace not loaded');
  return ctx;
}
export const ru = {
  pages: {
    home: 'Обзор',
    imports: 'Импорт',
    mapping: 'Сопоставление',
    issues: 'Качество данных',
    documents: 'Документы',
    matches: 'Сверка',
    reports: 'Отчёты',
    exports: 'Экспорт',
    jobs: 'Журнал',
  },
  roles: { admin: 'Контролёр', operator: 'Оператор', viewer: 'Наблюдатель' },
  states: {
    matched: 'Сверено',
    manual: 'Подтверждено',
    partial: 'Частично',
    unmatched: 'Без оплаты',
    ambiguous: 'Спорные',
    rejected: 'Отклонено',
    review: 'Повторная проверка',
    unallocated: 'Не распределено',
    queued: 'Ожидает',
    running: 'В работе',
    done: 'Готово',
    failed: 'Ошибка',
    cancelled: 'Отменено',
  } as Pairs,
  types: {
    catalog: 'Прайс-лист',
    orders: 'Заказы',
    bank: 'Банк',
    recognize: 'Распознавание',
    seed: 'Загрузка демо',
    normalize: 'Нормализация',
    report: 'Отчёт',
    export: 'Выгрузка',
    reconcile: 'Сверка',
    registry: 'Прайс-лист',
  } as Pairs,
  fields: {
    code: 'Номер',
    day: 'Дата',
    date: 'Дата',
    currency: 'Валюта',
    amount: 'Сумма',
    cost: 'Себестоимость',
    fee: 'Комиссия',
    product: 'Товар',
    party: 'Контрагент',
    reference: 'Номер заказа',
    direction: 'Тип операции',
    number: 'Номер счёта',
    items: 'Позиции',
    gross: 'Поступления',
    refunds: 'Возвраты',
    net: 'Выручка',
    profit: 'Результат',
    tax: 'Налог (оценка)',
    margin: 'Маржа',
    status: 'Статус',
    count: 'Заказы',
    exceptions: 'Исключения',
    recorded: 'Комиссия банка',
    reason: 'Причина',
    order: 'Заказ',
    payment: 'Оплата',
    refund: 'Возврат',
    source: 'Источник',
    kind: 'Реестр',
    confirmed: 'Подтверждено',
    state: 'Статус',
  } as Pairs,
};
export const locale = { ru };
export const isTable = (f: BlobInfo) => ['csv', 'xlsx'].includes(f.ext);
export const num = (n: string | number | undefined | null) =>
  n == null ? '—' : Number(n).toLocaleString('ru-RU', { maximumFractionDigits: 2 });
export const cash = (n: string | number | null | undefined, c = 'RUB') =>
  n == null
    ? '—'
    : Number(n).toLocaleString('ru-RU', {
        minimumFractionDigits: Number.isInteger(Number(n)) ? 0 : 2,
        maximumFractionDigits: 2,
      }) +
      ' ' +
      (c === 'RUB' ? '₽' : c);
export const dateLabel = (s: string) =>
  s
    ? new Intl.DateTimeFormat('ru-RU', { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(
        new Date(s),
      )
    : '—';
export const timeLabel = (s: string) =>
  new Date(s).toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
export const short = (s: string) => s.slice(0, 9);
export const rowsTotal = (ws: Workspace) => ws.batches.reduce((a, b) => a + b.good + b.bad, 0);
export const issueTotal = (ws: Workspace) => ws.batches.reduce((a, b) => a + b.bad, 0);
export const pending = (j: Job) => j.state === 'queued' || j.state === 'running';
export async function request<T>(path: string, csrf = '', data?: unknown, method?: string): Promise<T> {
  const form = data instanceof FormData;
  const response = await fetch(path, {
    method: method || (data !== undefined ? 'POST' : 'GET'),
    cache: 'no-store',
    headers: {
      'X-DataOffice': '1',
      ...(csrf ? { 'X-CSRF-Token': csrf } : {}),
      ...(!form && data !== undefined ? { 'Content-Type': 'application/json' } : {}),
    },
    body: form ? data : data !== undefined ? JSON.stringify(data) : undefined,
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(result?.detail || 'Сервис не ответил. Проверьте локальный сервер.');
  return result;
}
export function Badge({ value }: { value: string }) {
  return <span className={'badge ' + value}>{ru.states[value] || value}</span>;
}
export function Empty({ children }: { children: React.ReactNode }) {
  return (
    <div className="empty">
      <Inbox aria-hidden />
      {children}
    </div>
  );
}
export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <div className="modal-head">
        <h2>{title}</h2>
        <button className="icon" onClick={close} aria-label="Закрыть">
          <X />
        </button>
      </div>
      <div className="modal-content">{children}</div>
    </dialog>
  );
}
export function Origin({ id }: { id: string }) {
  const { source } = useOffice();
  return (
    <button className="link source" onClick={() => source(id)}>
      <FileSearch />
      Источник
    </button>
  );
}
export function Paginator({
  offset,
  size,
  n,
  set,
}: {
  offset: number;
  size: number;
  n: number;
  set: (x: number) => void;
}) {
  if (offset === 0 && n < size) return null;
  return (
    <div className="pager">
      <button className="icon" aria-label="Назад" onClick={() => set(offset - size)} disabled={!offset}>
        <ArrowLeft />
      </button>
      {n ? num(offset + 1) + '–' + num(offset + n) : 'Конец списка'}
      <button
        className="icon"
        aria-label="Дальше"
        onClick={() => set(offset + size)}
        disabled={n < size}
      >
        <ArrowRight />
      </button>
    </div>
  );
}
export function DataPairs({ data }: { data: Pairs }) {
  return (
    <dl className="details">
      {Object.entries(data)
        .filter(([k, v]) => v != null && !['id', 'source'].includes(k))
        .map(([k, v]) => (
          <React.Fragment key={k}>
            <dt>{ru.fields[k] || k}</dt>
            <dd>{typeof v === 'boolean' ? (v ? 'Да' : 'Нет') : String(v) || '—'}</dd>
          </React.Fragment>
        ))}
    </dl>
  );
}
export function History({ items }: { items: Review[] }) {
  return (
    <div className="history">
      {items.map((event, i) => (
        <details key={i}>
          <summary>
            {timeLabel(event.at)} · {event.actor} · {event.reason}
          </summary>
          <div className="cols">
            <DataPairs data={event.before} />
            <DataPairs data={event.after} />
          </div>
        </details>
      ))}
    </div>
  );
}
