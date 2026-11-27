import { useCallback, useEffect, useState } from "react";
import { api, ApiError, fmtTime } from "../api";
import type { Conversation } from "../api";
import { Empty, ErrorBox, Spinner } from "../components";
import { Clock, MessageCircle } from "lucide-react";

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

  const load = useCallback(async () => {
    setErr(null); setItems(null);
    try {
      const r = await api.conversations(0, 30);
      setItems(r.items); setMore(r.has_more); onUnread(r.unread_total);
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось загрузить диалоги");
    }
  }, [onAuthLost, onUnread]);

  useEffect(() => { void load(); }, [load]);

  const loadMore = async () => {
    if (!items) return;
    setLoadingMore(true);
    try {
      const r = await api.conversations(items.length, 30);
      setItems([...items, ...r.items]); setMore(r.has_more);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Ошибка"); } finally { setLoadingMore(false); }
  };

  return (
    <div className="page pad-top">
      <h2 className="page-title">Сообщения</h2>
      {err && <ErrorBox message={err} onRetry={load} />}
      {!err && items === null && <Spinner label="Загружаю диалоги…" />}
      {!err && items?.length === 0 && <Empty icon={<MessageCircle size={34} strokeWidth={1.4} />} title="Пока нет диалогов" text="Личные сообщения из Moodle появятся здесь. Новые диалоги пока создаются на сайте." />}
      {items && items.length > 0 && (
        <div className="list">
          {items.map((c) => (
            <button key={c.id} className="conv glass" onClick={() => onOpen(c)}>
              <div className="avatar">{c.name.trim().charAt(0).toUpperCase() || "?"}</div>
              <div className="grow col">
                <div className="row between">
                  <span className="strong ellipsis">{c.name}</span>
                  <span className="muted tiny">{fmtTime(c.last_time, tz)}</span>
                </div>
                <div className="row between gap-8">
                  <span className="muted small ellipsis">{c.has_scheduled && <Clock size={12} strokeWidth={1.8} className="inline-icon" />}{c.last_message || "Нет сообщений"}</span>
                  {c.unread > 0 && <span className="badge">{c.unread}</span>}
                </div>
              </div>
            </button>
          ))}
          {more && <button className="btn btn-ghost" disabled={loadingMore} onClick={loadMore}>{loadingMore ? "Загружаю…" : "Показать ещё"}</button>}
        </div>
      )}
    </div>
  );
}
