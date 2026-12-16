import {StrictMode, useEffect, useState, type FormEvent} from 'react';
import {createRoot} from 'react-dom/client';
import {api, ApiError, errorText, type User} from './api';
import './styles.css';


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
    {loading ? <main className="shell"><p className="muted">Загрузка…</p></main> : initialError ? <main className="shell"><p className="message error" role="alert">{initialError}</p><button onClick={() => void checkSession()}>Повторить</button></main> : user ? <main className="shell"><h1>Вы вошли в аккаунт</h1><p className="intro">Ваш логин: {user.login}.</p></main> : <Auth key={path} register={path === '/register'} navigate={navigate} onLogin={u => {setUser(u); setSessionMessage(''); navigate('/');}} sessionMessage={sessionMessage}/>}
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
    <p className="intro">Создайте аккаунт или войдите под своим логином.</p>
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

createRoot(document.getElementById('root')!).render(<StrictMode><App/></StrictMode>);
