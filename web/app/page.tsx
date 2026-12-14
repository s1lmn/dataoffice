'use client';
import React, { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  Activity,
  ArrowRight,
  ArrowUpFromLine,
  Check,
  ChevronRight,
  CircleAlert,
  Columns3,
  FileCheck2,
  Files,
  FileSpreadsheet,
  FolderOpen,
  History as HistoryIcon,
  LayoutDashboard,
  LoaderCircle,
  LogOut,
  Menu,
  Plus,
  ScanText,
  Scale,
  ShieldCheck,
  TableProperties,
  Upload,
  UserRound,
  X,
} from 'lucide-react';
import {
  AppContext,
  DataPairs,
  History,
  issueTotal,
  Job,
  Modal,
  Page,
  pending,
  request,
  Role,
  ru,
  Session,
  short,
  SourceData,
  Work,
  Workspace,
} from './domain';
import { Overview, Reports, Exports } from './reports';
import { Imports, Mapping, Quality, Jobs } from './tables';
import { Documents, Matches } from './review';

const nav: [Page, typeof Upload][] = [
  ['home', LayoutDashboard],
  ['imports', ArrowUpFromLine],
  ['mapping', Columns3],
  ['issues', FileCheck2],
  ['documents', ScanText],
  ['matches', Scale],
  ['reports', TableProperties],
  ['exports', FileSpreadsheet],
  ['jobs', HistoryIcon],
];
function Logo() {
  return (
    <div className="logo">
      <svg viewBox="0 0 34 34" fill="none" aria-hidden>
        <rect width="34" height="34" rx="10" fill="#a1eed1" />
        <path d="M8 10h11c4 0 7 3.1 7 7s-3 7-7 7H8V10Z" fill="#123a3b" />
        <path d="M12 14h7a3 3 0 1 1 0 6h-7v-6Z" fill="#a1eed1" />
        <path d="M8 16h8v2H8z" fill="#a1eed1" />
      </svg>
      DataOffice
    </div>
  );
}

function Login({ demo, onLogin }: { demo: boolean; onLogin: (s: Session) => void }) {
  const [role, setRole] = useState<Role>('admin'),
    [pwd, setPwd] = useState(''),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(false);
  async function enter(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      onLogin(await request<Session>('/login', '', { role, password: demo ? 'demo-' + role : pwd }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  }
  return (
    <main className="login-wrap">
      <section className="login-intro">
        <Logo />
        <div>
          <div className="eyebrow">РЕЕСТРЫ • ДОКУМЕНТЫ • СВЕРКА</div>
          <h1>
            От строки в файле
            <br />
            до строки <em>в отчёте.</em>
          </h1>
          <p>
            Найдите расхождения в платежах, проверьте распознанные счета и сохраните источник каждой
            суммы.
          </p>
        </div>
        <div className="flow">
          <Files /> <ChevronRight /> <ScanText /> <ChevronRight /> <Scale /> <ChevronRight />{' '}
          <TableProperties />
        </div>
      </section>
      <form onSubmit={enter} className="login-form">
        <div className="eyebrow">
          <ShieldCheck /> {demo ? 'ЛОКАЛЬНОЕ ДЕМО' : 'ЛОКАЛЬНАЯ ОБЛАСТЬ'}
        </div>
        <h2>Войти в DataOffice</h2>
        <p>
          {demo
            ? 'Только синтетические данные. Выберите, что хотите проверить.'
            : 'Укажите роль и пароль для входа.'}
        </p>
        {(['admin', 'operator', 'viewer'] as Role[]).map((r) => (
          <label key={r} className={'role ' + (r === role ? 'selected' : '')}>
            <input type="radio" name="role" value={r} checked={r === role} onChange={() => setRole(r)} />
            <span>
              <b>{ru.roles[r]}</b>
              <small>
                {r === 'admin'
                  ? 'Все функции и спорные платежи'
                  : r === 'operator'
                    ? 'Загрузка, проверка и выгрузка'
                    : 'Чтение без изменений'}
              </small>
            </span>
          </label>
        ))}
        {!demo && (
          <label>
            Пароль
            <input type="password" required value={pwd} onChange={(e) => setPwd(e.target.value)} />
          </label>
        )}
        {error && (
          <div role="alert" className="warning">
            {error}
          </div>
        )}
        <button className="primary" disabled={loading}>
          {loading ? 'Вход…' : 'Открыть рабочую область'}
          <ArrowRight />
        </button>
      </form>
    </main>
  );
}

export default function Home() {
  const [session, setSession] = useState<Session | null>(null),
    [demo, setDemo] = useState<boolean | null>(null),
    [ws, setWs] = useState<Workspace | null>(null);
  const [page, setPage] = useState<Page>('home'),
    [filter, setFilter] = useState(''),
    [mobile, setMobile] = useState(false);
  const [file, selectFile] = useState(''),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState(''),
    [problem, setProblem] = useState('');
  const [source, setSource] = useState<SourceData | null>(null);
  const api = useCallback(
    <T,>(p: string, data?: unknown, method?: string) => request<T>(p, session?.csrf, data, method),
    [session],
  );
  const refresh = useCallback(async () => {
    setWs(await api<Workspace>('/workspace'));
  }, [api]);
  function go(target: Page, filter = '') {
    setMobile(false);
    setProblem('');
    setNotice('');
    setPage(target);
    setFilter(filter);
    window.scrollTo(0, 0);
  }
  useEffect(() => {
    request<{ demo: boolean }>('/health')
      .then((r) => setDemo(r.demo))
      .catch((e) => setProblem(e.message));
    request<Session>('/session')
      .then(setSession)
      .catch(() => {});
  }, []);
  const working = ws?.jobs.some(pending);
  useEffect(() => {
    if (!session) return;
    function reload() {
      refresh().catch((e) => {
        setProblem(e.message);
        if (e.message.includes('войдите')) {
          setSession(null);
          setWs(null);
        }
      });
    }
    reload();
    const timer = window.setInterval(reload, working ? 1800 : 30000);
    return () => clearInterval(timer);
  }, [refresh, session, working]);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(''), 4700);
    return () => clearTimeout(timer);
  }, [notice]);
  function run(fn: () => Promise<void>, message = '') {
    if (busy) return;
    setBusy(true);
    setProblem('');
    setNotice('');
    fn()
      .then(async () => {
        if (message) setNotice(message);
        await refresh();
      })
      .catch((err) => setProblem(err.message))
      .finally(() => setBusy(false));
  }
  async function task(path: string, data: unknown) {
    const { job } = await api<{ job: string }>(path, data);
    for (let i = 0; i < 360; i++) {
      const status = await api<Job>('/jobs/' + job);
      if (status.state === 'done') return status;
      if (!pending(status)) throw Error(status.error || 'Задача отменена');
      await new Promise((resolve) => setTimeout(resolve, 550));
    }
    throw Error('Задача ещё в очереди. Текущий статус в журнале.');
  }
  async function logout() {
    await api('/logout', {});
    setSession(null);
    setWs(null);
    setNotice('');
    go('home');
  }
  if (demo === null || (session && !ws))
    return (
      <main className="boot">
        <Activity />
        {problem || 'Открываем рабочую область…'}
      </main>
    );
  if (!session || !ws)
    return (
      <Login
        demo={demo}
        onLogin={(s) => {
          setProblem('');
          setSession(s);
        }}
      />
    );
  const canEdit = session.role !== 'viewer',
    admin = session.role === 'admin';
  const ctx: AppContext = {
    session,
    ws,
    api,
    run,
    task,
    notice: setNotice,
    go,
    filter,
    refresh,
    busy,
    canEdit,
    admin,
    file,
    selectFile,
    source: (key) => run(async () => setSource(await api<SourceData>('/sources/' + key))),
  };
  const waiting = ws.jobs.filter(pending).length;
  const current = ws.jobs.find((j) => j.state === 'running');
  const dialog = typeof document !== 'undefined' ? document.querySelector('dialog[open]') : null;
  const alert = problem ? (
    <div className="toast red" role="alert">
      <CircleAlert />
      {problem}
      <button onClick={() => setProblem('')} aria-label="Скрыть">
        <X />
      </button>
    </div>
  ) : null;
  return (
    <Work.Provider value={ctx}>
      <div className="shell">
        {mobile && (
          <button className="shade" onClick={() => setMobile(false)} aria-label="Закрыть меню" />
        )}
        <aside className={mobile ? 'open' : ''}>
          <Logo />
          <div className="workspace">
            <FolderOpen />
            <span>
              <b>{session.demo ? 'Paper Lab' : 'Локальная база'}</b>
              <small>{session.demo ? 'Демоданные' : 'Рабочая область'}</small>
            </span>
          </div>
          <nav aria-label="Навигация">
            {nav.map(([id, Icon], i) => (
              <React.Fragment key={id}>
                {[1, 5, 8].includes(i) && (
                  <div className="group-title">
                    {i === 1 ? 'ОБРАБОТКА' : i === 5 ? 'ФИНАНСЫ' : 'СИСТЕМА'}
                  </div>
                )}
                <button onClick={() => go(id)} aria-current={page === id ? 'page' : undefined}>
                  <Icon />
                  {ru.pages[id]}
                  {id === 'issues' && issueTotal(ws) > 0 && (
                    <span className="count">{issueTotal(ws)}</span>
                  )}
                  {id === 'jobs' && waiting > 0 && <span className="count">{waiting}</span>}
                </button>
              </React.Fragment>
            ))}
          </nav>
          <div className="user">
            <span className="avatar">
              <UserRound />
            </span>
            <div>
              <b>{ru.roles[session.role]}</b>
              <small>{session.role} · local</small>
            </div>
            <button
              className="icon"
              aria-label="Выйти"
              title="Выйти"
              onClick={() => logout().catch((e) => setProblem(e.message))}
            >
              <LogOut />
            </button>
          </div>
        </aside>
        <main className="workarea">
          <header>
            <button className="icon mobile" onClick={() => setMobile(true)} aria-label="Меню">
              <Menu />
            </button>
            <span className="crumb">
              {session.demo ? 'Paper Lab' : 'Рабочая область'}
              <ChevronRight />
            </span>
            <b>{ru.pages[page]}</b>
            <div className="header-right">
              {waiting > 0 ? (
                <button className="link" onClick={() => go('jobs')}>
                  <LoaderCircle className="spin" />
                  {current ? ru.types[current.kind] : 'Очередь'} · {waiting}
                </button>
              ) : (
                <span className="online">
                  <i />
                  Локально
                </span>
              )}
              {session.demo && <span className="demo-mark">Демо</span>}
            </div>
          </header>
          <div className="content">
            <div className="page-title">
              <h1>{page === 'home' ? 'Обзор операций' : ru.pages[page]}</h1>
              {canEdit && page === 'home' && (
                <button className="primary" onClick={() => go('imports')}>
                  <Plus />
                  Импортировать
                </button>
              )}
            </div>
            {current?.kind === 'seed' && (
              <div className="seed">
                Подготовка пакета демоданных <progress max={100} value={current.progress} />{' '}
                {current.progress}%
              </div>
            )}
            {page === 'home' && <Overview />}
            {page === 'imports' && <Imports />}
            {page === 'mapping' && <Mapping />}
            {page === 'issues' && <Quality />}
            {page === 'documents' && <Documents />}
            {page === 'matches' && <Matches />}
            {page === 'reports' && <Reports />}
            {page === 'exports' && <Exports />}
            {page === 'jobs' && <Jobs />}
          </div>
        </main>
      </div>
      {source && (
        <Modal title="Источник строки" close={() => setSource(null)}>
          <h3>
            {source.file.name} · {source.row.sheet} : {source.row.line}
          </h3>
          <p className="hash">SHA-256 · {source.file.id}</p>
          <div className="cols">
            <div>
              <h4>Исходные значения</h4>
              <DataPairs data={source.row.raw} />
            </div>
            <div>
              <h4>После обработки</h4>
              {source.normalized ? (
                <DataPairs data={source.normalized} />
              ) : (
                <p>Есть ошибки. Строка не включена в реестр.</p>
              )}
            </div>
          </div>
          <h4>Правило · {short(source.batch.id)}</h4>
          <DataPairs data={source.batch.profile.mapping} />
          <History items={source.reviews} />
        </Modal>
      )}
      {dialog && problem ? createPortal(alert, dialog) : alert}
      {!problem && (busy || notice) && (
        <div className="toast" role="status">
          {busy ? (
            <>
              <LoaderCircle className="spin" />
              Обработка…
            </>
          ) : (
            <>
              <Check />
              {notice}
            </>
          )}
        </div>
      )}
    </Work.Provider>
  );
}
