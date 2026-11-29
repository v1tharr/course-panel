import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, BookOpen, ExternalLink, LogOut, Plus, RefreshCw, Search, X } from "lucide-react";
import { api, ApiError } from "../api";
import type { Course } from "../api";
import { Empty, ErrorBox, Glass, Sheet, Spinner } from "../components";
import { haptic, openExternal } from "../tg";

type Props = {
  onBack: () => void;
  onAuthLost: () => void;
};

export function Courses({ onBack, onAuthLost }: Props) {
  const [items, setItems] = useState<Course[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // Поиск по каталогу курсов Moodle
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Course[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchErr, setSearchErr] = useState<string | null>(null);
  const searchSeq = useRef(0);

  // Действия записи / отписки
  const [busyId, setBusyId] = useState<number | null>(null);
  const [keyTarget, setKeyTarget] = useState<Course | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [keyErr, setKeyErr] = useState<string | null>(null);

  const [leaveTarget, setLeaveTarget] = useState<Course | null>(null);
  const [leaveErr, setLeaveErr] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    setErr(null);
    if (silent) setRefreshing(true);
    else setItems(null);
    try {
      const r = await api.courses();
      setItems(r.items);
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось загрузить курсы");
    } finally {
      setRefreshing(false);
    }
  }, [onAuthLost]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    const q = query.trim();
    const seq = ++searchSeq.current;
    if (q.length < 2) {
      setFound(null);
      setSearching(false);
      setSearchErr(null);
      return;
    }
    setSearching(true);
    setSearchErr(null);
    const timer = setTimeout(async () => {
      try {
        const r = await api.searchCourses(q);
        if (seq !== searchSeq.current) return;
        setFound(r.items);
      } catch (e) {
        if (seq !== searchSeq.current) return;
        if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
        setFound([]);
        setSearchErr(e instanceof ApiError ? e.message : "Не удалось выполнить поиск");
      } finally {
        if (seq === searchSeq.current) setSearching(false);
      }
    }, 350);
    return () => clearTimeout(timer);
  }, [query, onAuthLost]);

  const markEnrolledLocally = (course: Course, enrolled: boolean) => {
    setFound((prev) => prev ? prev.map((c) => (c.id === course.id ? { ...c, enrolled } : c)) : prev);
    if (enrolled) {
      setItems((prev) => {
        if (!prev) return prev;
        if (prev.some((c) => c.id === course.id)) return prev;
        return [{ ...course, enrolled: true }, ...prev];
      });
    } else {
      setItems((prev) => (prev ? prev.filter((c) => c.id !== course.id) : prev));
    }
  };

  const enrol = async (course: Course, password = "") => {
    if (busyId !== null) return;
    setBusyId(course.id);
    setSearchErr(null);
    setKeyErr(null);
    try {
      await api.enrolCourse(course.id, password);
      haptic("success");
      setKeyTarget(null);
      setKeyInput("");
      markEnrolledLocally(course, true);
      void api.courses().then((r) => setItems(r.items)).catch(() => {});
    } catch (e) {
      haptic("error");
      if (e instanceof ApiError && e.code === "auth_expired") {
        setKeyTarget(null);
        return onAuthLost();
      }
      if (e instanceof ApiError && e.code === "enrol_key_required") {
        setKeyTarget(course);
        setKeyErr(password ? e.message : null);
        return;
      }
      const msg = e instanceof ApiError ? e.message : "Не удалось записаться на курс";
      if (keyTarget) setKeyErr(msg);
      else setSearchErr(msg);
    } finally {
      setBusyId(null);
    }
  };

  const unenrol = async () => {
    if (!leaveTarget || busyId !== null) return;
    const target = leaveTarget;
    setBusyId(target.id);
    setLeaveErr(null);
    try {
      await api.unenrolCourse(target.id);
      haptic("success");
      setLeaveTarget(null);
      markEnrolledLocally(target, false);
    } catch (e) {
      haptic("error");
      if (e instanceof ApiError && e.code === "auth_expired") {
        setLeaveTarget(null);
        return onAuthLost();
      }
      setLeaveErr(e instanceof ApiError ? e.message : "Не удалось отписаться от курса");
    } finally {
      setBusyId(null);
    }
  };

  const showSearch = query.trim().length >= 2;

  return (
    <div className="page pad-top">
      <div className="sub-head">
        <button type="button" className="icon-btn" onClick={onBack} aria-label="Назад">
          <ArrowLeft size={20} strokeWidth={1.8} />
        </button>
        <h2 className="grow ellipsis">Мои курсы</h2>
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
          placeholder="Найти курс в Moodle"
          aria-label="Поиск курсов"
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <button type="button" className="search-clear" onClick={() => setQuery("")} aria-label="Очистить поиск">
            <X size={15} strokeWidth={2} />
          </button>
        )}
      </div>

      {showSearch && (
        <div className="stack gap-8 search-section">
          <div className="muted tiny strong section-label">Найденные курсы</div>
          {searchErr && <div className="inline-error">{searchErr}</div>}
          {searching && found === null && <div className="muted small search-empty">Ищу курсы…</div>}
          {!searching && found?.length === 0 && !searchErr && (
            <div className="muted small search-empty">Ничего не найдено</div>
          )}
          {found && found.length > 0 && (
            <div className="list">
              {found.map((c) => (
                <Glass key={c.id} className="course-card">
                  <div className="course-top">
                    <div className="grow col gap-6">
                      <div className="strong course-title">{c.fullname}</div>
                      {(c.category || c.shortname) && (
                        <div className="muted tiny">
                          {[c.category, c.shortname].filter(Boolean).join(" · ")}
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="course-actions">
                    {c.url && (
                      <button
                        type="button"
                        className="btn btn-ghost small-btn course-btn"
                        onClick={() => openExternal(c.url)}
                      >
                        <ExternalLink size={14} strokeWidth={1.8} />
                        <span>Открыть</span>
                      </button>
                    )}
                    {c.enrolled ? (
                      <span className="status-chip tiny">Вы записаны</span>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-primary small-btn course-btn"
                        disabled={busyId === c.id}
                        onClick={() => void enrol(c)}
                      >
                        <Plus size={14} strokeWidth={2} />
                        <span>{busyId === c.id ? "Записываю…" : "Записаться"}</span>
                      </button>
                    )}
                  </div>
                </Glass>
              ))}
            </div>
          )}
        </div>
      )}

      {err && <ErrorBox message={err} onRetry={load} />}
      {!err && items === null && <Spinner label="Загружаю курсы…" />}
      {!err && items?.length === 0 && !showSearch && (
        <Empty
          icon={<BookOpen size={34} strokeWidth={1.4} />}
          title="Курсов пока нет"
          text="Найдите нужный курс через поиск выше и запишитесь."
        />
      )}
      {items && items.length > 0 && (
        <div className="stack gap-8">
          {showSearch && <div className="muted tiny strong section-label">Мои курсы</div>}
          <div className="list">
            {items.map((c) => (
              <Glass key={c.id} className="course-card">
                <div
                  className="course-top tap"
                  role="button"
                  tabIndex={0}
                  onClick={() => openExternal(c.url)}
                  onKeyDown={(e) => e.key === "Enter" && openExternal(c.url)}
                >
                  <div className="grow col gap-6">
                    <div className="strong course-title">{c.fullname}</div>
                    {(c.category || c.shortname) && (
                      <div className="muted tiny">
                        {[c.category, c.shortname].filter(Boolean).join(" · ")}
                      </div>
                    )}
                    {c.progress !== null && (
                      <div className="course-prog-row">
                        <div className="course-prog-bar">
                          <div
                            className="course-prog-fill"
                            style={{ width: `${Math.min(100, Math.max(0, Math.round(c.progress)))}%` }}
                          />
                        </div>
                        <span className="muted tiny">{Math.round(c.progress)}%</span>
                      </div>
                    )}
                  </div>
                </div>
                <div className="course-actions">
                  {c.url && (
                    <button
                      type="button"
                      className="btn btn-ghost small-btn course-btn"
                      onClick={() => openExternal(c.url)}
                    >
                      <ExternalLink size={14} strokeWidth={1.8} />
                      <span>Открыть в Moodle</span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn btn-ghost btn-danger-ghost small-btn course-btn"
                    disabled={busyId === c.id}
                    onClick={() => { setLeaveTarget(c); setLeaveErr(null); }}
                  >
                    <LogOut size={14} strokeWidth={1.8} />
                    <span>Отписаться</span>
                  </button>
                </div>
              </Glass>
            ))}
          </div>
        </div>
      )}

      <Sheet
        open={!!keyTarget}
        onClose={() => { if (busyId === null) { setKeyTarget(null); setKeyInput(""); setKeyErr(null); } }}
        title="Кодовое слово"
      >
        <div className="stack gap-12">
          <div className="muted small">
            Для записи на курс «{keyTarget?.fullname}» требуется кодовое слово от преподавателя.
          </div>
          <label className="field">
            <span>Кодовое слово</span>
            <input
              value={keyInput}
              placeholder="Введите ключ записи"
              onChange={(e) => setKeyInput(e.target.value)}
            />
          </label>
          {keyErr && <div className="inline-error">{keyErr}</div>}
          <button
            type="button"
            className="btn btn-primary"
            disabled={!keyInput.trim() || busyId !== null}
            onClick={() => keyTarget && void enrol(keyTarget, keyInput.trim())}
          >
            {busyId !== null ? "Записываю…" : "Записаться"}
          </button>
        </div>
      </Sheet>

      <Sheet
        open={!!leaveTarget}
        onClose={() => { if (busyId === null) { setLeaveTarget(null); setLeaveErr(null); } }}
        title="Отписаться от курса?"
      >
        <div className="stack gap-12">
          <div className="muted small">
            Вы отпишетесь от курса «{leaveTarget?.fullname}».
          </div>
          {leaveErr && <div className="inline-error">{leaveErr}</div>}
          <div className="row gap-8">
            <button
              type="button"
              className="btn btn-danger grow"
              disabled={busyId !== null}
              onClick={() => void unenrol()}
            >
              {busyId !== null ? "Отписываю…" : "Отписаться"}
            </button>
            {leaveErr && leaveTarget?.url && (
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => openExternal(leaveTarget.url)}
              >
                В Moodle
              </button>
            )}
          </div>
        </div>
      </Sheet>
    </div>
  );
}
