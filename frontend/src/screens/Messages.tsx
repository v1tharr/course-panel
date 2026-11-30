import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, fmtLastAccess, fmtTime, loadDraft } from "../api";
import type { Conversation, MemberInfo } from "../api";
import { Empty, ErrorBox, Sheet, Spinner } from "../components";
import { Clock, MessageCircle, RefreshCw, Search, X } from "lucide-react";
import { haptic } from "../tg";

type Props = {
  tz: string;
  onOpen: (c: Conversation) => void;
  onAuthLost: () => void;
  onUnread: (n: number) => void;
};

export function Messages({ tz, onOpen, onAuthLost, onUnread }: Props) {
  const [items, setItems] = useState<Conversation[] | null>(null);
  const [more, setMore] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  // Поиск новых собеседников: запрос уходит через 350 мс после последнего символа.
  const [query, setQuery] = useState("");
  const [people, setPeople] = useState<MemberInfo[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchErr, setSearchErr] = useState<string | null>(null);
  const [trace, setTrace] = useState<string[]>([]);
  const searchSeq = useRef(0);

  // Шит первого сообщения: диалог в Moodle создаётся сам при отправке.
  const [target, setTarget] = useState<MemberInfo | null>(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sheetErr, setSheetErr] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    setErr(null);
    if (silent) setRefreshing(true);
    else setItems(null);
    try {
      const r = await api.conversations(0, 30);
      setItems(r.items); setMore(r.has_more); onUnread(r.unread_total);
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось загрузить диалоги");
    } finally {
      setRefreshing(false);
    }
  }, [onAuthLost, onUnread]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const q = query.trim();
    const seq = ++searchSeq.current;
    if (q.length < 2) { setPeople(null); setSearching(false); setSearchErr(null); setTrace([]); return; }
    setSearching(true); setSearchErr(null);
    const timer = setTimeout(async () => {
      try {
        const r = await api.searchContacts(q);
        if (seq !== searchSeq.current) return;   // ответ на устаревший ввод не показываем
        setPeople(r.items);
        setTrace(r.trace ?? []);
      } catch (e) {
        if (seq !== searchSeq.current) return;
        if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
        setPeople([]);
        setSearchErr(e instanceof ApiError ? e.message : "Не удалось выполнить поиск");
      } finally {
        if (seq === searchSeq.current) setSearching(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [query, onAuthLost]);

  const loadMore = async () => {
    if (!items) return;
    setLoadingMore(true);
    try {
      const r = await api.conversations(items.length, 30);
      setItems([...items, ...r.items]); setMore(r.has_more);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Ошибка"); } finally { setLoadingMore(false); }
  };

  const openPerson = (p: MemberInfo) => {
    // Если личный диалог уже есть — открываем его, иначе пишем первое сообщение.
    const existing = items?.find((c) => !c.is_group && c.member_ids.includes(p.id));
    if (existing) { onOpen(existing); return; }
    setTarget(p); setDraft(""); setSheetErr(null);
  };

  const sendFirst = async () => {
    const body = draft.trim();
    if (!target || !body || sending) return;
    setSending(true); setSheetErr(null);
    try {
      await api.sendToUser(target.id, body);
      haptic("success");
      const name = target.fullname;
      const userId = target.id;
      setTarget(null); setDraft(""); setQuery(""); setPeople(null);
      const r = await api.conversations(0, 30);
      setItems(r.items); setMore(r.has_more); onUnread(r.unread_total);
      const created = r.items.find((c) => !c.is_group && c.member_ids.includes(userId));
      if (created) onOpen(created);
      else setErr(`Сообщение отправлено (${name}). Диалог появится в списке после обновления.`);
    } catch (e) {
      haptic("error");
      if (e instanceof ApiError && e.code === "auth_expired") { setTarget(null); return onAuthLost(); }
      setSheetErr(e instanceof ApiError ? e.message : "Не удалось отправить");
    } finally { setSending(false); }
  };

  const showPeople = query.trim().length >= 2;

  return (
    <div className="page pad-top">
      <div className="sub-head">
        <h2 className="grow">Сообщения</h2>
        <button
          type="button"
          className="icon-btn"
          onClick={() => void load(true)}
          disabled={refreshing}
          aria-label="Обновить"
        >
          <RefreshCw size={18} strokeWidth={1.8} className={refreshing ? "spin" : undefined} />
        </button>
      </div>

      <div className="search-field glass">
        <Search size={17} strokeWidth={1.8} className="search-icon" />
        <input
          className="search-input"
          value={query}
          placeholder="Найти человека"
          aria-label="Поиск людей"
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <button className="search-clear" onClick={() => setQuery("")} aria-label="Очистить поиск">
            <X size={15} strokeWidth={2} />
          </button>
        )}
      </div>

      {showPeople && (
        <div className="stack gap-8 search-section">
          <div className="muted tiny strong section-label">Люди</div>
          {searchErr && <div className="inline-error">{searchErr}</div>}
          {searching && people === null && <div className="muted small search-empty">Ищу…</div>}
          {!searching && people?.length === 0 && !searchErr && (
            <>
              <div className="muted small search-empty">Никого не нашли</div>
              {trace.length > 0 && <div className="muted tiny search-trace">{trace.join(" · ")}</div>}
            </>
          )}
          {people && people.length > 0 && (
            <div className="list">
              {people.map((p) => (
                <button key={p.id} className="conv glass contact-row" onClick={() => openPerson(p)}>
                  <div className="avatar">{p.fullname.trim().charAt(0).toUpperCase() || "?"}</div>
                  <div className="grow col">
                    <span className="strong ellipsis">{p.fullname}</span>
                    <span className={`muted tiny${p.is_online ? " online-text" : ""}`}>
                      {p.is_online
                        ? "В сети"
                        : p.show_online_status && p.last_access
                          ? fmtLastAccess(p.last_access, tz)
                          : "Статус скрыт"}
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {err && <ErrorBox message={err} onRetry={load} />}
      {!err && items === null && <Spinner label="Загружаю диалоги…" />}
      {!err && items?.length === 0 && !showPeople && (
        <Empty icon={<MessageCircle size={34} strokeWidth={1.4} />} title="Пока нет диалогов" text="Найдите человека через поиск выше и напишите первое сообщение." />
      )}
      {items && items.length > 0 && (
        <div className="stack gap-8 search-section">
          <div className="muted tiny strong section-label">Диалоги</div>
          <div className="list">
          {items.map((c) => {
            const draft = loadDraft(c.id).trim();
            return (
              <button key={c.id} className="conv glass" onClick={() => onOpen(c)}>
                <div className="avatar">{c.name.trim().charAt(0).toUpperCase() || "?"}</div>
                <div className="grow col">
                  <div className="row between">
                    <span className="strong ellipsis">{c.name}</span>
                    <span className="muted tiny">{fmtTime(c.last_time, tz)}</span>
                  </div>
                  <div className="row between gap-8">
                    <span className="muted small ellipsis">
                      {draft ? (
                        <><span className="draft-tag">Черновик: </span>{draft}</>
                      ) : (
                        <>{c.has_scheduled && <Clock size={12} strokeWidth={1.8} className="inline-icon" />}{c.last_message || "Нет сообщений"}</>
                      )}
                    </span>
                    {c.unread > 0 && <span className="badge">{c.unread}</span>}
                  </div>
                </div>
              </button>
            );
          })}
          {more && <button className="btn btn-ghost" disabled={loadingMore} onClick={loadMore}>{loadingMore ? "Загружаю…" : "Показать ещё"}</button>}
          </div>
        </div>
      )}

      <Sheet open={!!target} onClose={() => { if (!sending) setTarget(null); }} title="Новое сообщение">
        <div className="stack gap-12">
          <div className="row gap-12">
            <span className="avatar">{target?.fullname.trim().charAt(0).toUpperCase() || "?"}</span>
            <div className="col grow">
              <span className="strong ellipsis">{target?.fullname}</span>
              <span className="muted tiny">Диалог создастся в Moodle автоматически</span>
            </div>
          </div>
          <label className="field">
            <span>Текст</span>
            <textarea rows={4} value={draft} placeholder="Сообщение…" onChange={(e) => setDraft(e.target.value)} />
          </label>
          {sheetErr && <div className="inline-error">{sheetErr}</div>}
          <button className="btn btn-primary" disabled={!draft.trim() || sending} onClick={sendFirst}>
            {sending ? "Отправляю…" : "Отправить"}
          </button>
        </div>
      </Sheet>
    </div>
  );
}
