import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError, fmtLastAccess, fmtTime, loadDraft, localInputToUtc, saveDraft, tzLabel, utcToLocalInput } from "../api";
import type { Conversation, MemberInfo, Message, Scheduled } from "../api";
import { Empty, Glass, Sheet, Spinner } from "../components";
import { ChevronLeft, Clock, PenLine, Send } from "lucide-react";
import { haptic } from "../tg";

type Props = { conv: Conversation; tz: string; onBack: () => void; onAuthLost: () => void };

const STATUS_LABEL: Record<Scheduled["status"], string> = {
  pending: "Запланировано",
  sending: "Отправляется",
  sent: "Отправлено",
  failed_auth: "Нужен вход",
  failed: "Ошибка",
  unknown_result: "Проверьте диалог",
  cancelled: "Отменено",
};

export function Chat({ conv, tz, onBack, onAuthLost }: Props) {
  const [msgs, setMsgs] = useState<Message[] | null>(null);
  const [more, setMore] = useState(false);
  const [sched, setSched] = useState<Scheduled[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [text, setText] = useState(() => loadDraft(conv.id));
  const [sending, setSending] = useState(false);
  const [sheet, setSheet] = useState(false);
  const [when, setWhen] = useState("");
  const [sheetErr, setSheetErr] = useState<string | null>(null);
  const [peer, setPeer] = useState<MemberInfo | null>(null);
  const [peerOpen, setPeerOpen] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { setText(loadDraft(conv.id)); }, [conv.id]);
  useEffect(() => { saveDraft(conv.id, text); }, [conv.id, text]);

  const load = async () => {
    setErr(null); setMsgs(null);
    try {
      const r = await api.messages(conv.id, 0, 30);
      setMsgs(r.items); setMore(r.has_more); setSched(r.scheduled);
      requestAnimationFrame(() => endRef.current?.scrollIntoView({ block: "end" }));
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось загрузить переписку");
    }
  };
  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [conv.id]);

  const loadPeer = async () => {
    if (conv.is_group) return;
    try {
      const r = await api.member(conv.id);
      setPeer(r.member);
    } catch {
      setPeer(null);
    }
  };
  useEffect(() => { void loadPeer(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [conv.id]);

  const openPeer = () => {
    setPeerOpen(true);
    void loadPeer();
  };

  const peerStatus = !peer
    ? "Нет данных"
    : !peer.show_online_status
      ? "Статус скрыт"
      : peer.is_online ? "В сети" : "Не в сети";

  const older = async () => {
    if (!msgs) return;
    try {
      const r = await api.messages(conv.id, msgs.length, 30);
      setMsgs([...r.items, ...msgs]); setMore(r.has_more);
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Ошибка"); }
  };

  const send = async () => {
    const body = text.trim();
    if (!body || sending) return;
    setSending(true);
    try {
      await api.send(conv.id, body);
      setText(""); haptic("success");
      const r = await api.messages(conv.id, 0, 30);
      setMsgs(r.items); setMore(r.has_more);
      requestAnimationFrame(() => endRef.current?.scrollIntoView({ behavior: "smooth" }));
    } catch (e) {
      haptic("error");
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось отправить");
    } finally { setSending(false); }
  };

  const openSheet = () => {
    const d = new Date(Date.now() + 5 * 60 * 1000);
    d.setSeconds(0, 0);
    setWhen(utcToLocalInput(Math.floor(d.getTime() / 1000)));
    setSheetErr(null); setSheet(true);
  };

  const submitSchedule = async () => {
    const body = text.trim();
    const at = localInputToUtc(when, tz);
    if (!body) return setSheetErr("Введите текст сообщения");
    if (!at) return setSheetErr("Выберите дату и время");
    if (at < Math.floor(Date.now() / 1000) + 20) return setSheetErr("Время должно быть в будущем");
    setSending(true);
    try {
      await api.schedule({ conversation_id: conv.id, text: body, send_at: at });
      setText(""); setSheet(false); haptic("success");
      const r = await api.messages(conv.id, 0, 30);
      setSched(r.scheduled);
    } catch (e) {
      setSheetErr(e instanceof ApiError ? e.message : "Не удалось запланировать");
    } finally { setSending(false); }
  };

  const act = async (fn: () => Promise<unknown>) => {
    try { await fn(); const r = await api.messages(conv.id, 0, 30); setSched(r.scheduled); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "Ошибка"); }
  };

  const pending = useMemo(() => sched.filter((s) => s.status !== "sent" && s.status !== "cancelled"), [sched]);

  return (
    <div className="chat-shell">
      <header className="chat-head glass">
        <button className="icon-btn" onClick={onBack} aria-label="Назад"><ChevronLeft size={22} strokeWidth={1.8} /></button>
        {!conv.is_group && (
          <button className="chat-avatar" onClick={openPeer} aria-label="Профиль собеседника">
            <span className="avatar">{conv.name.trim().charAt(0).toUpperCase() || "?"}</span>
          </button>
        )}
        <div className="grow">
          <div className="strong ellipsis">{conv.name}</div>
          <div className={`muted tiny${peer?.show_online_status && peer.is_online ? " online-text" : ""}`}>
            {conv.is_group ? "Групповой диалог" : peer ? peerStatus : "Личный диалог"}
          </div>
        </div>
      </header>

      <div className="chat-body">
        {err && <div className="inline-error">{err}</div>}
        {msgs === null && <Spinner label="Загружаю историю…" />}
        {msgs?.length === 0 && <Empty icon={<PenLine size={34} strokeWidth={1.4} />} title="Сообщений нет" text="Напишите первое сообщение." />}
        {more && <button className="btn btn-ghost small-btn center-self" onClick={older}>Загрузить историю</button>}
        {msgs?.map((m) => (
          <div key={m.id} className={`bubble ${m.mine ? "mine" : "theirs"}`}>
            <div className="bubble-text">{m.text}</div>
            <div className="bubble-time">{fmtTime(m.time, tz, true)}</div>
          </div>
        ))}
        <div ref={endRef} />
      </div>

      {pending.length > 0 && (
        <div className="sched-strip">
          {pending.map((s) => (
            <Glass key={s.id} className={`sched-item s-${s.status}`}>
              <div className="row between gap-8">
                <span className="tiny muted"><Clock size={12} strokeWidth={1.8} className="inline-icon" />{fmtTime(s.send_at, tz, true)}</span>
                <span className="tiny status-chip">{STATUS_LABEL[s.status]}</span>
              </div>
              <div className="small clamp-2">{s.text}</div>
              {s.error_message && <div className="tiny muted">{s.error_message}</div>}
              <div className="row gap-6 wrap">
                {s.status === "pending" && (
                  <>
                    <button className="chip" onClick={() => { setText(s.text); setWhen(utcToLocalInput(s.send_at)); setSheet(true); }}>Изменить</button>
                    <button className="chip danger" onClick={() => act(() => api.cancelScheduled(s.id))}>Отменить</button>
                  </>
                )}
                {(s.status === "failed_auth" || s.status === "failed") && (
                  <>
                    <button className="chip" onClick={() => act(() => api.retryScheduled(s.id))}>Отправить снова</button>
                    <button className="chip" onClick={() => act(() => api.cancelScheduled(s.id))}>Отменить</button>
                  </>
                )}
                {s.status === "unknown_result" && (
                  <>
                    <button className="chip" onClick={() => act(() => api.resolveScheduled(s.id))}>Сообщение дошло</button>
                    <button className="chip danger" onClick={() => act(() => api.retryScheduled(s.id))}>Отправить ещё раз</button>
                  </>
                )}
              </div>
            </Glass>
          ))}
        </div>
      )}

      <div className="composer glass">
        <textarea
          rows={1} value={text} placeholder="Сообщение…"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }}
        />
        <button className="icon-btn clock" onClick={openSheet} aria-label="Запланировать" title="Запланировать отправку"><Clock size={18} strokeWidth={1.8} /></button>
        <button className="send-btn" disabled={!text.trim() || sending} onClick={send} aria-label="Отправить"><Send size={18} strokeWidth={1.8} /></button>
      </div>

      <Sheet open={sheet} onClose={() => setSheet(false)} title="Отложенная отправка">
        <div className="stack gap-12">
          <label className="field">
            <span>Когда отправить</span>
            <input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} />
          </label>
          <div className="muted small">Часовой пояс: {tzLabel(tz)}. Время хранится на сервере в UTC.</div>
          <label className="field">
            <span>Текст</span>
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          {sheetErr && <div className="inline-error">{sheetErr}</div>}
          <button className="btn btn-primary" disabled={sending} onClick={submitSchedule}>
            {sending ? "Сохраняю…" : "Запланировать"}
          </button>
        </div>
      </Sheet>

      <Sheet open={peerOpen} onClose={() => setPeerOpen(false)} title="Собеседник">
        <div className="stack gap-12">
          <div className="row gap-12">
            <span className="avatar big">{(peer?.fullname || conv.name).trim().charAt(0).toUpperCase() || "?"}</span>
            <div className="col">
              <div className="strong">{peer?.fullname || conv.name}</div>
              <div className="muted small">{peerStatus}</div>
            </div>
          </div>
          {peer && peer.last_access > 0 && (
            <div className="muted small">{fmtLastAccess(peer.last_access, tz)}</div>
          )}
          {!peer && <div className="muted small">Данные профиля недоступны.</div>}
        </div>
      </Sheet>
    </div>
  );
}
