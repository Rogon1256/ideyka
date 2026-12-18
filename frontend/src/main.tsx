import {StrictMode, useEffect, useState, type FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import {api, ApiError, errorText, type Grant, type Idea, type Rights, type User} from './api';
import './styles.css';

const emptyRights: Rights = {can_read: true, can_update: false, can_delete: false};
const rightLabels: [keyof Rights, string][] = [['can_read', 'Чтение'], ['can_update', 'Изменение'], ['can_delete', 'Удаление']];

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [initialError, setInitialError] = useState('');
  const [path, setPath] = useState(location.pathname);
  const [sessionMessage, setSessionMessage] = useState('');
  function navigate(next: string) { history.pushState({}, '', next); setPath(next); }
  async function checkSession() {
    setLoading(true); setInitialError('');
    try { setUser(await api<User>('/me')); }
    catch (e) { if (!(e instanceof ApiError && e.status === 401)) setInitialError(errorText(e)); }
    finally { setLoading(false); }
  }
  useEffect(() => {
    void checkSession();
    const pop = () => setPath(location.pathname);
    const expired = () => { setUser(null); setSessionMessage('Сессия истекла. Войдите снова.'); };
    window.addEventListener('popstate', pop); window.addEventListener('session-expired', expired);
    return () => { window.removeEventListener('popstate', pop); window.removeEventListener('session-expired', expired); };
  }, []);
  const [logoutError, setLogoutError] = useState('');
  const [loggingOut, setLoggingOut] = useState(false);
  async function logout() {
    setLoggingOut(true); setLogoutError('');
    try { await api('/logout', 'POST'); setUser(null); navigate('/login'); }
    catch (e) { setLogoutError(errorText(e)); }
    finally { setLoggingOut(false); }
  }
  return <>
    <header className="site-header"><div className="header-inner"><a className="brand" href="/" onClick={e => {e.preventDefault(); navigate('/');}}>идейка<span>.</span></a>{user && <div className="account"><span>{user.login}</span><button className="quiet" disabled={loggingOut} onClick={() => void logout()}>Выйти</button></div>}</div></header>
    {logoutError && <p className="shell message error" role="alert">{logoutError}</p>}
    {loading ? <main className="shell"><p className="muted">Загрузка…</p></main> : initialError ? <main className="shell"><p className="message error" role="alert">{initialError}</p><button onClick={() => void checkSession()}>Повторить</button></main> : user ? <Dashboard user={user}/> : <Auth key={path} register={path === '/register'} navigate={navigate} onLogin={u => {setUser(u); setSessionMessage(''); navigate('/');}} sessionMessage={sessionMessage}/>}
    <footer className="site-footer">Лабораторная работа 4 · Вариант 2 · Дискреционный доступ</footer>
  </>;
}

function Auth({register, navigate, onLogin, sessionMessage}: {register: boolean; navigate: (p: string) => void; onLogin: (u: User) => void; sessionMessage: string}) {
  const [login, setLogin] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(''); setSuccess('');
    try {
      if (register) {
        const result = await api<{message: string}>('/register', 'POST', {login, password});
        setSuccess(result.message); setPassword('');
      } else onLogin(await api<User>('/login', 'POST', {login, password}));
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }
  return <main className="auth-layout">
    <div className="eyebrow">Место для ваших идей</div><h1>{register ? 'Начнём с аккаунта' : 'С возвращением'}</h1>
    <p className="intro">Записывайте идеи, отмечайте результат<br/>и решайте, у кого будет к ним доступ.</p>
    <nav className="auth-tabs" aria-label="Вход и регистрация">{[['/login', 'Вход'], ['/register', 'Регистрация']].map(([p, label]) => <a key={p} href={p} aria-current={(register ? p === '/register' : p === '/login') ? 'page' : undefined} onClick={e => {e.preventDefault(); navigate(p);}}>{label}</a>)}</nav>
    {sessionMessage && <p className="message" role="status">{sessionMessage}</p>}
    <form className="auth-form" onSubmit={submit}>
      <label htmlFor="login">Логин</label><input id="login" autoComplete="username" value={login} onChange={e => setLogin(e.target.value)} required minLength={register ? 3 : 1} maxLength={32} pattern={register ? '[A-Za-z0-9._\\-]+' : undefined} aria-describedby={register ? 'login-help' : undefined}/>
      {register && <p id="login-help" className="field-help">3–32 символа: латиница, цифры, точка, _ или -.</p>}
      <label htmlFor="password">Пароль</label><input id="password" type="password" autoComplete={register ? 'new-password' : 'current-password'} value={password} onChange={e => setPassword(e.target.value)} required minLength={register ? 8 : 1} maxLength={128} aria-describedby={register ? 'password-help' : undefined}/>
      {register && <p id="password-help" className="field-help">8–128 символов: заглавная и строчная латинские буквы, цифра и спецсимвол.</p>}
      {error && <p className="message error" role="alert">{error}</p>}{success && <p className="message success" role="status">{success} <a href="/login" onClick={e => {e.preventDefault(); navigate('/login');}}>Войти</a></p>}
      <button className="primary full" disabled={busy}>{busy ? 'Подождите…' : register ? 'Создать аккаунт' : 'Войти'}</button>
    </form>
  </main>;
}

function Dashboard({user}: {user: User}) {
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [text, setText] = useState('');
  const [worked, setWorked] = useState(false);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState('');
  const [opening, setOpening] = useState(false);
  const [checked, setChecked] = useState<Idea | null>(null);
  const [checkError, setCheckError] = useState('');
  const [checkSuccess, setCheckSuccess] = useState('');
  async function refresh() {
    setError('');
    try { setIdeas(await api<Idea[]>('/ideas')); }
    catch (e) { setError(errorText(e)); }
    finally { setLoading(false); }
  }
  useEffect(() => {void refresh();}, [user.id]);
  async function create(e: FormEvent) {
    e.preventDefault(); setCreating(true); setError(''); setMessage('');
    try { await api('/ideas', 'POST', {text, worked}); setText(''); setWorked(false); setMessage('Идея добавлена. Вы её владелец.'); await refresh(); }
    catch (e) { setError(errorText(e)); }
    finally { setCreating(false); }
  }
  async function check(e: FormEvent) {
    e.preventDefault(); setOpening(true); setChecked(null); setCheckError(''); setCheckSuccess('');
    try { const idea = await api<Idea>(`/ideas/${openId}`); setChecked(idea); setCheckSuccess('Доступ разрешён. Вы можете прочитать идею.'); }
    catch (e) { setCheckError(`${e instanceof ApiError ? `${e.status} · ` : ''}${errorText(e)}`); }
    finally { setOpening(false); }
  }
  return <main className="shell dashboard">
    <div className="page-heading"><div><div className="eyebrow">Личное и общее</div><h1>Ваши идеи</h1><p className="intro">Всё начинается с одной мысли.</p></div><button className="quiet" onClick={() => void refresh()}>Обновить список</button></div>
    <section className="new-idea" aria-labelledby="new-heading"><h2 id="new-heading">Новая идейка</h2><form onSubmit={create}><label className="sr-only" htmlFor="new-text">Идейка</label><textarea id="new-text" placeholder="Что хочется попробовать?" value={text} onChange={e => setText(e.target.value)} required maxLength={5000} rows={3}/><div className="form-bottom"><label className="check"><input type="checkbox" checked={worked} onChange={e => setWorked(e.target.checked)}/>Прокнула?</label><button className="primary" disabled={creating || !text.trim()}>{creating ? 'Добавляем…' : 'Добавить идею'}</button></div></form></section>
    {error && <p className="message error" role="alert">{error}</p>}{message && <p className="message success" role="status">{message}</p>}
    <div className="section-heading"><h2>Доступные вам <span className="count">{ideas.length}</span></h2><span className="muted small">Ваши и те, которыми с вами поделились</span></div>
    {loading ? <p className="muted">Загрузка идей…</p> : ideas.length === 0 ? <div className="empty"><h3>Пока ни одной идеи</h3><p>Добавьте первую выше или попросите владельца открыть доступ.</p></div> : <div className="idea-list">{ideas.map(idea => <IdeaCard key={idea.id} idea={idea} refresh={refresh}/>)}</div>}
    <section className="access-check" aria-labelledby="check-heading"><h2 id="check-heading">Проверить доступ</h2><p className="muted small">Введите номер идеи, полученный от владельца. Сервер проверит право чтения.</p><form className="inline-form" onSubmit={check}><label htmlFor="idea-id" className="sr-only">Номер идеи</label><input id="idea-id" type="number" min="1" step="1" required placeholder="Номер идеи" value={openId} onChange={e => setOpenId(e.target.value)}/><button disabled={opening}>{opening ? 'Проверяем…' : 'Открыть'}</button></form>{checkError && <p className="message error" role="alert">{checkError}</p>}{checkSuccess && <p className="message success" role="status">{checkSuccess}</p>}{checked && <div className="checked-result"><p>{checked.text}</p><span className="muted small">Идея #{checked.id} · {checked.worked ? 'Прокнула' : 'Пока не прокнула'}</span></div>}</section>
  </main>;
}

function IdeaCard({idea, refresh}: {idea: Idea; refresh: () => Promise<void>}) {
  const [editing, setEditing] = useState(false);
  const [sharing, setSharing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [text, setText] = useState(idea.text || '');
  const [worked, setWorked] = useState(idea.worked ? 'true' : 'false');
  const [updateText, setUpdateText] = useState(false);
  const [updateWorked, setUpdateWorked] = useState(false);
  const [pendingWorked, setPendingWorked] = useState<boolean | null>(null);
  const canRead = idea.permissions.can_read;
  function startEdit() {setText(idea.text || ''); setWorked(idea.worked ? 'true' : 'false'); setUpdateText(false); setUpdateWorked(false); setEditing(true); setError('');}
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('');
    const payload: {text?: string; worked?: boolean} = {};
    if (canRead || updateText) payload.text = text;
    if (canRead || updateWorked) payload.worked = worked === 'true';
    try { await api(`/ideas/${idea.id}`, 'PATCH', payload); setEditing(false); await refresh(); }
    catch (e) {setError(errorText(e));}
    finally {setBusy(false);}
  }
  async function toggle(next: boolean) {
    setPendingWorked(next); setBusy(true); setError('');
    try {await api(`/ideas/${idea.id}`, 'PATCH', {worked: next}); await refresh();}
    catch (e) {setError(errorText(e));}
    finally {setPendingWorked(null); setBusy(false);}
  }
  async function remove() {
    setBusy(true); setError('');
    try {await api(`/ideas/${idea.id}`, 'DELETE'); await refresh();}
    catch (e) {setError(errorText(e));}
    finally {setBusy(false);}
  }
  return <article className="idea-card" aria-label={`Идея ${idea.id}`}>
    <div className="idea-meta"><span>#{idea.id} · {idea.is_owner ? 'Вы владелец' : `Владелец: ${idea.owner_login}`}</span><span className="rights-label">{idea.is_owner ? 'Полный доступ' : rightLabels.filter(([k]) => idea.permissions[k]).map(([,label]) => label).join(', ')}</span></div>
    {editing ? <form className="edit-form" onSubmit={save}>
      {!canRead && <p className="muted small">Чтение не разрешено. Можно задать новые значения выбранных полей.</p>}
      {!canRead && <label className="check"><input type="checkbox" checked={updateText} onChange={e => setUpdateText(e.target.checked)}/>Изменить текст</label>}
      <label htmlFor={`text-${idea.id}`}>Идейка</label><textarea id={`text-${idea.id}`} value={text} onChange={e => setText(e.target.value)} disabled={!canRead && !updateText} required={canRead || updateText} maxLength={5000} rows={3}/>
      {!canRead && <label className="check"><input type="checkbox" checked={updateWorked} onChange={e => setUpdateWorked(e.target.checked)}/>Изменить результат</label>}
      <label className="check"><input type="checkbox" checked={worked === 'true'} onChange={e => setWorked(String(e.target.checked))} disabled={!canRead && !updateWorked}/>Прокнула?</label>
      <div className="actions"><button className="primary" disabled={busy || (!canRead && !updateText && !updateWorked)}>{busy ? 'Сохраняем…' : 'Сохранить'}</button><button type="button" disabled={busy} onClick={() => setEditing(false)}>Отмена</button></div>
    </form> : <>
      <p className="idea-text">{canRead ? idea.text : 'Текст скрыт: нет права чтения.'}</p>
      <div className="card-bottom">{canRead && <label className="check"><input type="checkbox" checked={pendingWorked ?? Boolean(idea.worked)} disabled={!idea.permissions.can_update || busy} onChange={e => void toggle(e.target.checked)}/>Прокнула?</label>}<div className="actions">{idea.permissions.can_update && <button className="quiet" onClick={startEdit}>Изменить</button>}{idea.is_owner && <button className="quiet" aria-expanded={sharing} onClick={() => setSharing(!sharing)}>Доступ</button>}{idea.permissions.can_delete && <button className="quiet danger" onClick={() => setConfirmDelete(true)}>Удалить</button>}</div></div>
    </>}
    {confirmDelete && <div className="delete-confirm"><p>Удалить идею #{idea.id}? Восстановить её не получится.</p><div className="actions"><button className="danger" disabled={busy} onClick={() => void remove()}>Да, удалить</button><button disabled={busy} onClick={() => setConfirmDelete(false)}>Отмена</button></div></div>}
    {error && <p className="message error" role="alert">{error}</p>}{sharing && <Sharing ideaId={idea.id}/>}
  </article>;
}

function Sharing({ideaId}: {ideaId: number}) {
  const [grants, setGrants] = useState<Grant[]>([]);
  const [login, setLogin] = useState('');
  const [rights, setRights] = useState<Rights>({...emptyRights});
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  async function load() {
    try {setGrants(await api<Grant[]>(`/ideas/${ideaId}/permissions`));}
    catch (e) {setError(errorText(e));}
    finally {setLoading(false);}
  }
  useEffect(() => {void load();}, [ideaId]);
  async function save(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(''); setMessage('');
    try {await api(`/ideas/${ideaId}/permissions`, 'PUT', {login, ...rights}); setMessage('Права сохранены.'); setLogin(''); setRights({...emptyRights}); await load();}
    catch (e) {setError(errorText(e));}
    finally {setBusy(false);}
  }
  async function revoke(userId: number) {
    setBusy(true); setError(''); setMessage('');
    try {await api(`/ideas/${ideaId}/permissions/${userId}`, 'DELETE'); setMessage('Доступ отозван.'); await load();}
    catch (e) {setError(errorText(e));}
    finally {setBusy(false);}
  }
  return <section className="sharing" aria-label={`Доступ к идее ${ideaId}`}><h3>Кто может работать с идеей</h3><p className="muted small">Права независимы. Изменение разрешает редактировать текст и флажок в обе стороны.</p>
    {loading ? <p className="muted small">Загрузка прав…</p> : grants.length === 0 ? <p className="muted small">Пока доступ есть только у вас.</p> : <ul className="grant-list">{grants.map(g => <li key={g.user_id}><div><strong>{g.login}</strong><span className="muted small">{rightLabels.filter(([k]) => g[k]).map(([,label]) => label).join(', ')}</span></div><div className="actions"><button className="quiet" disabled={busy} onClick={() => {setLogin(g.login); setRights({can_read:g.can_read, can_update:g.can_update, can_delete:g.can_delete});}}>Настроить</button><button className="quiet danger" disabled={busy} onClick={() => void revoke(g.user_id)}>Отозвать</button></div></li>)}</ul>}
    <form onSubmit={save}><label htmlFor={`share-${ideaId}`}>Логин пользователя</label><input id={`share-${ideaId}`} value={login} onChange={e => setLogin(e.target.value)} required minLength={3} maxLength={32} placeholder="Уже зарегистрированный пользователь"/><fieldset disabled={busy}><legend className="sr-only">Права доступа</legend><div className="permission-checks">{rightLabels.map(([key,label]) => <label className="check" key={key}><input type="checkbox" checked={rights[key]} onChange={e => setRights({...rights, [key]:e.target.checked})}/>{label}</label>)}</div></fieldset><p className="field-help">Все флажки сняты — доступ будет отозван.</p><button disabled={busy}>{busy ? 'Сохраняем…' : 'Сохранить права'}</button></form>{error && <p className="message error" role="alert">{error}</p>}{message && <p className="message success" role="status">{message}</p>}
  </section>;
}

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);
