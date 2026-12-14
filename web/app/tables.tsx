'use client';
import { useEffect, useState } from 'react';
import {
  ArrowRight,
  FileSpreadsheet,
  FolderSync,
  RefreshCw,
  Save,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import {
  Badge,
  BlobInfo,
  Empty,
  isTable,
  Modal,
  num,
  Origin,
  Pairs,
  Paginator,
  Profile,
  ru,
  short,
  timeLabel,
  useOffice,
} from './domain';

export function Imports() {
  const { ws, api, busy, run, go, selectFile, canEdit, admin, notice } = useOffice();
  const [drag, setDrag] = useState(false),
    [summary, setSummary] = useState<string[]>([]),
    [remove, setRemove] = useState<BlobInfo | null>(null);
  const [kind, setKind] = useState('tables');
  const list = ws.files.filter((f) => (kind === 'tables' ? isTable(f) : !isTable(f)));
  function upload(incoming: FileList | null) {
    const files = Array.from(incoming || []);
    if (!files.length || busy || !canEdit) return;
    setSummary([]);
    run(async () => {
      if (files.length > 30) throw Error('Выберите не более 30 файлов за раз');
      const events = [];
      let first = '';
      for (const f of files) {
        try {
          if (f.size > 10 * 1024 * 1024) throw Error('Лимит файла 10 МиБ');
          const fd = new FormData();
          fd.append('file', f);
          const item = await api<BlobInfo & { duplicate: boolean }>('/imports', fd);
          if (!first && isTable(item)) first = item.id;
          events.push(
            f.name +
              ' · ' +
              (item.duplicate
                ? 'дубликат, повторной записи нет'
                : isTable(item)
                  ? 'готов к сопоставлению'
                  : 'в очереди OCR'),
          );
        } catch (e) {
          events.push(f.name + ' · ' + (e as Error).message);
        }
        setSummary([...events]);
      }
      if (first) {
        selectFile(first);
        setKind('tables');
      } else setKind('docs');
      notice('Обработано файлов: ' + events.length);
    });
  }
  return (
    <div className="stack">
      {canEdit && (
        <section className="panel">
          <label
            className={'dropzone ' + (drag ? 'drag' : '')}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              upload(e.dataTransfer.files);
            }}
          >
            <UploadCloud />
            <span>
              <b>Перетащите файлы сюда</b>
              <small>CSV UTF-8, XLSX, PDF, PNG, JPG · до 10 МиБ · до 30 файлов</small>
            </span>
            <span className="secondary">Выбрать файлы</span>
            <input
              className="file-input"
              multiple
              type="file"
              disabled={busy}
              aria-label="Файлы для импорта"
              accept=".csv,.xlsx,.pdf,.png,.jpg,.jpeg"
              onChange={(e) => {
                upload(e.target.files);
                e.target.value = '';
              }}
            />
          </label>
          {summary.length > 0 && (
            <div className="upload-result" role="status">
              {summary.map((s, i) => (
                <div key={i}>{s}</div>
              ))}
            </div>
          )}
        </section>
      )}
      <section className="panel flush">
        <div className="tabs">
          <button aria-pressed={kind === 'tables'} onClick={() => setKind('tables')}>
            Таблицы · {ws.files.filter(isTable).length}
          </button>
          <button aria-pressed={kind === 'docs'} onClick={() => setKind('docs')}>
            Документы · {ws.files.filter((f) => !isTable(f)).length}
          </button>
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Файл</th>
                <th>SHA-256</th>
                <th>Загружен</th>
                <th>Обработано</th>
                <th>Исключения</th>
                <th>Действия</th>
              </tr>
            </thead>
            <tbody>
              {list.map((f) => {
                const batches = ws.batches.filter((b) => b.file_id === f.id);
                const doc = ws.docs.find((d) => d.id === f.id);
                return (
                  <tr key={f.id}>
                    <td>
                      <div className="name">
                        <FileSpreadsheet />
                        {f.name}
                      </div>
                    </td>
                    <td title={f.id} className="mono">
                      {short(f.id)}
                    </td>
                    <td>{timeLabel(f.created)}</td>
                    <td>
                      {isTable(f)
                        ? batches.length
                          ? num(batches.reduce((n, b) => n + b.good, 0))
                          : 'Ожидает'
                        : doc
                          ? doc.confirmed
                            ? 'Проверен'
                            : 'Извлечён'
                          : 'См. журнал'}
                    </td>
                    <td>{isTable(f) ? num(batches.reduce((n, b) => n + b.bad, 0)) : '—'}</td>
                    <td>
                      <div className="actions">
                        {isTable(f) ? (
                          canEdit ? (
                            <button
                              className="link"
                              onClick={() => {
                                selectFile(f.id);
                                go('mapping');
                              }}
                            >
                              Сопоставить <ArrowRight />
                            </button>
                          ) : (
                            '—'
                          )
                        ) : (
                          doc && (
                            <button className="link" onClick={() => go('documents', f.id)}>
                              К полям
                            </button>
                          )
                        )}
                        {admin && !batches.length && !doc && (
                          <button
                            aria-label={'Удалить ' + f.name}
                            className="icon"
                            onClick={() => setRemove(f)}
                          >
                            <Trash2 />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {!list.length && <Empty>Загрузите первый файл</Empty>}
      </section>
      <div className="muted inline">
        <FolderSync />
        Автоимпорт из локальной папки: {ws.watch >= 10 ? 'каждые ' + ws.watch + ' с' : 'выключен'}.
        Настройка в RUNBOOK.md.
      </div>
      {remove && (
        <Modal title="Удалить необработанный файл?" close={() => setRemove(null)}>
          <p>{remove.name}</p>
          <button
            className="danger"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api('/imports/' + remove.id, {}, 'DELETE');
                setRemove(null);
              }, 'Файл удалён')
            }
          >
            Удалить файл
          </button>
        </Modal>
      )}
    </div>
  );
}

type Preview = {
  sheets: string[];
  sheet: string;
  headers: string[];
  mapping: Pairs;
  rows: { line: number; raw: Pairs; data: Pairs; errors: Pairs }[];
};
const defaults = { kind: 'catalog', sheet: '', header: 1, mapping: {} };
export function Mapping() {
  const { ws, api, file, selectFile, run, task, busy, canEdit, notice } = useOffice();
  const files = ws.files.filter(isTable);
  const target =
    files.find((f) => f.id === file) ||
    files.find((f) => !ws.batches.some((b) => b.file_id === f.id)) ||
    files[0];
  const initial = ws.batches.find((b) => b.file_id === target?.id);
  const [profile, setProfile] = useState<Profile>(initial?.profile || defaults);
  const [view, setView] = useState<Preview | null>(null),
    [name, setName] = useState(''),
    [error, setError] = useState('');
  const [multi, setMulti] = useState<string[]>([]),
    [chooser, setChooser] = useState(false);
  const id = target?.id;
  useEffect(() => {
    if (!id || !canEdit) return;
    let live = true;
    setView(null);
    setError('');
    const handle = setTimeout(
      () =>
        api<Preview>('/mappings/preview', { file: id, profile })
          .then((v) => {
            if (live) setView(v);
          })
          .catch((e) => {
            if (live) setError(e.message);
          }),
      130,
    );
    return () => {
      clearTimeout(handle);
      live = false;
    };
  }, [id, api, profile, canEdit]);
  if (!canEdit) return <Empty>Нужны права оператора.</Empty>;
  if (!target) return <Empty>Сначала загрузите таблицу.</Empty>;
  function start(ids: string[]) {
    run(async () => {
      const messages: string[] = [];
      for (const file of ids) {
        const row = files.find((f) => f.id === file);
        try {
          const job = await task('/imports/' + file + '/run', profile);
          messages.push(
            (row?.name || '') +
              ' · ' +
              (job.result.reused
                ? 'повтор без изменений'
                : 'принято: ' + job.result.good + ', исключений: ' + job.result.bad),
          );
        } catch (e) {
          messages.push((row?.name || '') + ' · ' + (e as Error).message);
        }
      }
      setChooser(false);
      setMulti([]);
      setError(messages.join('\n'));
      notice('Обработка завершена');
    });
  }
  const available = files.filter((f) => !ws.batches.some((b) => b.file_id === f.id));
  return (
    <div className="stack">
      <section className="panel">
        <div className="form-grid">
          <label>
            Источник
            <select
              value={id}
              onChange={(e) => {
                selectFile(e.target.value);
                setProfile(
                  ws.batches.find((b) => b.file_id === e.target.value)?.profile || {
                    ...profile,
                    sheet: '',
                    mapping: {},
                  },
                );
              }}
            >
              {files.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Назначение
            <select
              value={profile.kind}
              onChange={(e) => setProfile({ ...profile, kind: e.target.value, mapping: {} })}
            >
              {['catalog', 'orders', 'bank'].map((k) => (
                <option key={k} value={k}>
                  {ru.types[k]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Лист
            <select
              value={profile.sheet}
              onChange={(e) => setProfile({ ...profile, sheet: e.target.value, mapping: {} })}
            >
              <option value="">Первый доступный</option>
              {view?.sheets.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          <label>
            Строка заголовков
            <input
              type="number"
              min={1}
              max={25}
              value={profile.header}
              onChange={(e) =>
                setProfile({ ...profile, header: Number(e.target.value) || 1, mapping: {} })
              }
            />
          </label>
        </div>
        <div className="form-grid profile">
          <label>
            Версия профиля
            <select
              value=""
              onChange={(e) => {
                const p = ws.profiles.find((p) => p.id === e.target.value);
                if (p) {
                  setProfile(p.config);
                  setName(p.name);
                }
              }}
            >
              <option value="">Загрузить сохранённый</option>
              {ws.profiles.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · v{p.version}
                </option>
              ))}
            </select>
          </label>
          <label>
            Имя профиля
            <input
              value={name}
              maxLength={80}
              onChange={(e) => setName(e.target.value)}
              placeholder="Мой профиль"
            />
          </label>
          <button
            className="secondary"
            disabled={busy || !name.trim() || !view}
            onClick={() =>
              run(async () => {
                await api('/profiles', { name, profile });
              }, 'Версия профиля сохранена')
            }
          >
            <Save />
            Сохранить
          </button>
        </div>
      </section>
      {error && (
        <div role="status" className="message">
          {error}
        </div>
      )}
      {view ? (
        <>
          <section className="panel">
            <div className="section-head">
              <h2>Колонки</h2>
              <span className="micro">Пустой профиль подбирает поля по заголовкам</span>
            </div>
            <div className="form-grid">
              {Object.entries(view.mapping).map(([key, value]) => (
                <label key={key}>
                  {ru.fields[key]}
                  <select
                    value={value}
                    onChange={(e) =>
                      setProfile({ ...profile, mapping: { ...profile.mapping, [key]: e.target.value } })
                    }
                  >
                    <option value="">Выберите колонку</option>
                    {view.headers.map((h) => (
                      <option key={h}>{h}</option>
                    ))}
                  </select>
                </label>
              ))}
            </div>
          </section>
          <section className="panel flush">
            <div className="bar-head">
              <h2>Предпросмотр · {view.rows.length}</h2>
              <small>Проверка уникальности внутри выборки</small>
            </div>
            <div className="scroll">
              <table className="before">
                <thead>
                  <tr>
                    <th>Строка</th>
                    {Object.keys(view.mapping).map((k) => (
                      <th key={k}>{ru.fields[k]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {view.rows.map((r) => (
                    <tr key={r.line}>
                      <td>№ {r.line}</td>
                      {Object.entries(view.mapping).map(([k, h]) => (
                        <td key={k}>
                          <small>{r.raw[h] || '—'}</small>
                          <b className={r.errors[k] ? 'issue' : ''}>{r.errors[k] || r.data[k] || '0'}</b>
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="actions pad">
              <button className="primary" disabled={busy} onClick={() => start([id])}>
                Обработать файл <ArrowRight />
              </button>
              <button
                className="secondary"
                disabled={busy || !available.length}
                onClick={() => setChooser(true)}
              >
                Применить к пакету
              </button>
            </div>
          </section>
        </>
      ) : (
        !error && <Empty>Читаем данные…</Empty>
      )}
      {chooser && (
        <Modal title="Обработать новые таблицы" close={() => setChooser(false)}>
          <p>К выбранным файлам будет применён текущий профиль. Проверьте, что тип реестра совпадает.</p>
          {available.map((f) => (
            <label className="tick" key={f.id}>
              <input
                type="checkbox"
                checked={multi.includes(f.id)}
                onChange={(e) =>
                  setMulti(e.target.checked ? [...multi, f.id] : multi.filter((i) => i !== f.id))
                }
              />
              {f.name}
            </label>
          ))}
          <button className="primary" disabled={!multi.length || busy} onClick={() => start(multi)}>
            Обработать · {multi.length}
          </button>
        </Modal>
      )}
    </div>
  );
}

type Issue = {
  id: string;
  raw: Pairs;
  errors: Pairs;
  line: number;
  name: string;
  sheet: string;
  kind: string;
  resolved: boolean;
};
export function Quality() {
  const { api, run, canEdit, busy, ws } = useOffice();
  const [list, setList] = useState<Issue[]>([]),
    [item, setItem] = useState<Issue | null>(null),
    [values, setValues] = useState<Pairs>({});
  const [resolved, setResolved] = useState(false),
    [offset, setOffset] = useState(0),
    [error, setError] = useState('');
  const count = ws.batches.reduce((a, b) => a + b.bad, 0),
    size = 40;
  useEffect(() => {
    api<Issue[]>('/issues?resolved=' + resolved + '&offset=' + offset + '&limit=' + size)
      .then(setList)
      .catch((e) => setError(e.message));
  }, [api, resolved, offset, count]);
  return (
    <section className="panel flush">
      <div className="tabs">
        <button
          onClick={() => {
            setResolved(false);
            setOffset(0);
          }}
          aria-pressed={!resolved}
        >
          Исключения · {count}
        </button>
        <button
          onClick={() => {
            setResolved(true);
            setOffset(0);
          }}
          aria-pressed={resolved}
        >
          Исправлено
        </button>
      </div>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Файл</th>
              <th>Строка</th>
              <th>Причина</th>
              <th>Проверка</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id}>
                <td>{r.name}</td>
                <td>
                  {r.sheet} : {r.line}
                </td>
                <td>
                  {Object.entries(r.errors).map(([k, v]) => (
                    <div key={k}>
                      <b className="issue">{ru.fields[k]}</b> · {v}
                    </div>
                  ))}
                </td>
                <td>
                  <Origin id={r.id} />
                </td>
                <td>
                  {!resolved && canEdit ? (
                    <button
                      className="link"
                      onClick={() => {
                        setItem(r);
                        setValues(r.raw);
                      }}
                    >
                      Исправить <ArrowRight />
                    </button>
                  ) : (
                    <Badge value={resolved ? 'done' : 'queued'} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!list.length && <Empty>{error || 'Нет строк в этом разделе'}</Empty>}
      <Paginator size={size} offset={offset} set={setOffset} n={list.length} />
      {item && (
        <Modal title={'Исправить строку ' + item.line} close={() => setItem(null)}>
          <p>
            {item.name} · {Object.values(item.errors).join('; ')}
          </p>
          <div className="cols">
            {Object.entries(values).map(([k, v]) => (
              <label key={k}>
                {k}
                <input value={v} onChange={(e) => setValues({ ...values, [k]: e.target.value })} />
              </label>
            ))}
          </div>
          <p>Оригинал сохранится в истории. Коррекция пройдёт все проверки повторно.</p>
          <button
            className="primary"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api('/issues/' + item.id + '/correct', { changes: values });
                setItem(null);
              }, 'Строка принята в реестр')
            }
          >
            Проверить и принять
          </button>
        </Modal>
      )}
    </section>
  );
}

export function Jobs() {
  const { ws, api, run, canEdit, busy, refresh } = useOffice();
  const [events, setEvents] = useState(false);
  return (
    <section className="panel flush">
      <div className="tabs">
        <button aria-pressed={!events} onClick={() => setEvents(false)}>
          Очередь
        </button>
        <button aria-pressed={events} onClick={() => setEvents(true)}>
          Действия
        </button>
        <button className="icon" aria-label="Обновить" disabled={busy} onClick={() => run(refresh)}>
          <RefreshCw />
        </button>
      </div>
      <div className="scroll">
        {events ? (
          <table>
            <thead>
              <tr>
                <th>Время</th>
                <th>Роль</th>
                <th>Действие</th>
                <th>Объект</th>
              </tr>
            </thead>
            <tbody>
              {ws.events.map((e) => (
                <tr key={e.id}>
                  <td>{timeLabel(e.at)}</td>
                  <td>{e.actor}</td>
                  <td>{e.event}</td>
                  <td className="mono">{short(e.target)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Время</th>
                <th>Задача</th>
                <th>Роль</th>
                <th>Прогресс</th>
                <th>Статус</th>
                <th>Подробности</th>
              </tr>
            </thead>
            <tbody>
              {ws.jobs.map((job) => (
                <tr key={job.id}>
                  <td>{timeLabel(job.created)}</td>
                  <td>{ru.types[job.kind]}</td>
                  <td>{job.actor}</td>
                  <td>
                    <progress max={100} value={job.progress} />
                  </td>
                  <td>
                    <Badge value={job.state} />
                  </td>
                  <td>
                    {job.error || short(job.id)}
                    {canEdit && job.state === 'queued' && job.kind !== 'seed' && (
                      <button
                        className="link"
                        disabled={busy}
                        onClick={() =>
                          run(async () => {
                            await api('/jobs/' + job.id + '/cancel', {});
                          }, 'Задача отменена')
                        }
                      >
                        Отменить
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {!(events ? ws.events : ws.jobs).length && <Empty>Здесь появятся события</Empty>}
    </section>
  );
}
