import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Home as HomeIcon, MessageCircle, User } from "lucide-react";
import { api, ApiError } from "./api";
import type { Connection, Conversation, ModuleId } from "./api";
import { ErrorBox, Spinner } from "./components";
import { Chat } from "./screens/Chat";
import { Connect } from "./screens/Connect";
import { Courses } from "./screens/Courses";
import { Grades } from "./screens/Grades";
import { Home } from "./screens/Home";
import { Messages } from "./screens/Messages";
import { Notifications } from "./screens/Notifications";
import { Profile } from "./screens/Profile";
import { inTelegram, tg } from "./tg";

type Tab = "home" | "messages" | "profile" | "notifications" | "courses" | "grades";
type Boot = { dev: boolean; demo: boolean; hosts: string[]; disabledModules: ModuleId[] };

const HIDDEN_KEY = "cp_hidden_modules";
const ALL_MODULES: ModuleId[] = ["courses", "grades", "notifications"];

function loadHiddenModules(): ModuleId[] {
  try {
    const raw = localStorage.getItem(HIDDEN_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((m): m is ModuleId => ALL_MODULES.includes(m));
  } catch {
    return [];
  }
}

export function App() {
  const [boot, setBoot] = useState<Boot | null>(null);
  const [conn, setConn] = useState<Connection | null | undefined>(undefined);
  const [fatal, setFatal] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [chat, setChat] = useState<Conversation | null>(null);
  const [unread, setUnread] = useState<number | null>(null);
  const [notifUnread, setNotifUnread] = useState<number | null>(null);
  const [warning, setWarning] = useState<string | null>(null);
  const [reconnecting, setReconnecting] = useState(false);
  const [hiddenModules, setHiddenModules] = useState<ModuleId[]>(loadHiddenModules);

  const toggleModule = useCallback((id: ModuleId, visible: boolean) => {
    setHiddenModules((prev) => {
      const next = visible ? prev.filter((m) => m !== id) : [...new Set([...prev, id])];
      try { localStorage.setItem(HIDDEN_KEY, JSON.stringify(next)); } catch { /* private mode */ }
      return next;
    });
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [c, s] = await Promise.all([api.config(), api.session()]);
      setBoot({
        dev: c.dev_mode,
        demo: c.demo_available,
        hosts: c.allowed_hosts,
        disabledModules: c.disabled_modules ?? [],
      });
      setConn(s.connection);
      setFatal(null);
    } catch (e) {
      setFatal(e instanceof ApiError ? e.message : "Не удалось связаться с сервером");
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  const showCourses = !boot?.disabledModules.includes("courses") && !hiddenModules.includes("courses");
  const showGrades = !boot?.disabledModules.includes("grades") && !hiddenModules.includes("grades");
  const showNotifications = !boot?.disabledModules.includes("notifications") && !hiddenModules.includes("notifications");

  useEffect(() => {
    if (!conn || conn.status !== "active") {
      setUnread(null);
      setNotifUnread(null);
      return;
    }
    let alive = true;
    api.conversations(0, 30)
      .then((r) => { if (alive) setUnread(r.unread_total); })
      .catch(() => { if (alive) setUnread(0); });
    if (showNotifications) {
      api.notifications()
        .then((r) => { if (alive) setNotifUnread(r.unread); })
        .catch(() => {});
    } else {
      setNotifUnread(null);
    }
    return () => { alive = false; };
  }, [conn, showNotifications]);

  // Кнопка «Назад» Telegram закрывает диалог или внутренние разделы Главной.
  useEffect(() => {
    const b = tg()?.BackButton;
    if (!b) return;
    const isSub = tab === "notifications" || tab === "courses" || tab === "grades";
    const back = () => {
      if (chat) setChat(null);
      else if (isSub) setTab("home");
    };
    if (chat || isSub) { b.show(); b.onClick(back); }
    else b.hide();
    return () => { b.offClick(back); };
  }, [chat, tab]);

  const authLost = useCallback(() => { setChat(null); void refresh(); }, [refresh]);

  if (fatal) {
    return (
      <div className="page pad-top">
        <ErrorBox message={inTelegram() || !boot ? fatal : fatal} onRetry={refresh} />
        {!inTelegram() && <p className="muted small center">Откройте приложение из Telegram или включите DEV_MODE на сервере для проверки в браузере.</p>}
      </div>
    );
  }
  if (conn === undefined || !boot) return <div className="page"><Spinner label="Запуск…" /></div>;

  if (conn === null || reconnecting) {
    return (
      <>
        <Backdrop />
        <Connect
          allowedHosts={boot.hosts}
          demoAvailable={boot.demo}
          reconnectUrl={conn?.base_url}
          onDone={(c, w) => { setConn(c); setWarning(w ?? null); setReconnecting(false); setTab("home"); }}
        />
      </>
    );
  }

  const expired = conn.status !== "active";

  if (chat) {
    return (
      <>
        <Backdrop />
        <Chat conv={chat} tz={conn.timezone} onBack={() => setChat(null)} onAuthLost={authLost} />
      </>
    );
  }

  return (
    <>
      <Backdrop />
      {boot.dev && <div className="dev-ribbon">DEV</div>}
      <main className="main">
        {warning && <div className="inline-error mx" onClick={() => setWarning(null)}>{warning}</div>}
        {expired && tab !== "profile" ? (
          <div className="page pad-top">
            <ErrorBox message="Доступ к Moodle истёк. Подключите аккаунт заново — запланированные сообщения сохранены." onRetry={() => setReconnecting(true)} />
          </div>
        ) : (
          <>
            {tab === "home" && (
              <Home
                conn={conn}
                unread={unread}
                notifUnread={notifUnread}
                showCourses={showCourses}
                showGrades={showGrades}
                showNotifications={showNotifications}
                onOpenMessages={() => setTab("messages")}
                onOpenNotifications={() => setTab("notifications")}
                onOpenCourses={() => setTab("courses")}
                onOpenGrades={() => setTab("grades")}
              />
            )}
            {tab === "notifications" && showNotifications && (
              <Notifications
                tz={conn.timezone}
                onBack={() => setTab("home")}
                onAuthLost={authLost}
                onUnread={setNotifUnread}
              />
            )}
            {tab === "courses" && showCourses && (
              <Courses
                onBack={() => setTab("home")}
                onAuthLost={authLost}
              />
            )}
            {tab === "grades" && showGrades && (
              <Grades
                onBack={() => setTab("home")}
                onAuthLost={authLost}
              />
            )}
            {tab === "messages" && <Messages tz={conn.timezone} onOpen={setChat} onAuthLost={authLost} onUnread={setUnread} />}
            {tab === "profile" && (
              <Profile
                conn={conn}
                disabledModules={boot.disabledModules}
                hiddenModules={hiddenModules}
                onToggleModule={toggleModule}
                onChange={refresh}
                onReconnect={() => setReconnecting(true)}
              />
            )}
          </>
        )}
      </main>
      <nav className="tabbar glass-strong" aria-label="Навигация">
        <TabBtn id="home" cur={tab} set={setTab} icon={<HomeIcon size={20} strokeWidth={1.6} />} label="Главная" />
        <TabBtn id="messages" cur={tab} set={setTab} icon={<MessageCircle size={20} strokeWidth={1.6} />} label="Сообщения" badge={unread ?? 0} />
        <TabBtn id="profile" cur={tab} set={setTab} icon={<User size={20} strokeWidth={1.6} />} label="Профиль" />
      </nav>
    </>
  );
}

function TabBtn({ id, cur, set, icon, label, badge = 0 }: { id: Tab; cur: Tab; set: (t: Tab) => void; icon: ReactNode; label: string; badge?: number }) {
  return (
    <button className={`tab ${cur === id ? "active" : ""}`} onClick={() => set(id)} aria-current={cur === id}>
      <span className="tab-icon">{icon}{badge > 0 && <i className="tab-badge">{badge > 99 ? "99+" : badge}</i>}</span>
      <span className="tab-label">{label}</span>
    </button>
  );
}

function Backdrop() {
  return <div className="backdrop" aria-hidden><i className="orb o1" /><i className="orb o2" /><i className="orb o3" /></div>;
}
