import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Award, ChevronRight, ExternalLink, RefreshCw } from "lucide-react";
import { api, ApiError } from "../api";
import type { CourseGrade, GradeItem } from "../api";
import { Empty, ErrorBox, Glass, Spinner } from "../components";
import { openExternal } from "../tg";

type Props = {
  onBack: () => void;
  onAuthLost: () => void;
};

export function Grades({ onBack, onAuthLost }: Props) {
  const [items, setItems] = useState<CourseGrade[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // Детализация оценок по выбранному курсу
  const [selected, setSelected] = useState<CourseGrade | null>(null);
  const [details, setDetails] = useState<GradeItem[] | null>(null);
  const [detailErr, setDetailErr] = useState<string | null>(null);
  const [detailRefreshing, setDetailRefreshing] = useState(false);

  const load = useCallback(async (silent = false) => {
    setErr(null);
    if (silent) setRefreshing(true);
    else setItems(null);
    try {
      const r = await api.grades();
      setItems(r.items);
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setErr(e instanceof ApiError ? e.message : "Не удалось загрузить оценки");
    } finally {
      setRefreshing(false);
    }
  }, [onAuthLost]);

  useEffect(() => { void load(); }, [load]);

  const loadDetails = useCallback(async (courseId: number, silent = false) => {
    setDetailErr(null);
    if (silent) setDetailRefreshing(true);
    else setDetails(null);
    try {
      const r = await api.courseGrades(courseId);
      setDetails(r.items);
    } catch (e) {
      if (e instanceof ApiError && e.code === "auth_expired") return onAuthLost();
      setDetailErr(e instanceof ApiError ? e.message : "Не удалось загрузить оценки по элементам");
    } finally {
      setDetailRefreshing(false);
    }
  }, [onAuthLost]);

  const openCourse = (g: CourseGrade) => {
    setSelected(g);
    void loadDetails(g.course_id);
  };

  if (selected) {
    const moodleUrl = selected.grade_url || selected.course_url;
    return (
      <div className="page pad-top">
        <div className="sub-head">
          <button
            type="button"
            className="icon-btn"
            onClick={() => { setSelected(null); setDetails(null); setDetailErr(null); }}
            aria-label="Назад к оценкам"
          >
            <ArrowLeft size={20} strokeWidth={1.8} />
          </button>
          <h2 className="grow ellipsis">{selected.course_name}</h2>
          <button
            type="button"
            className="icon-btn"
            onClick={() => void loadDetails(selected.course_id, true)}
            disabled={detailRefreshing}
            aria-label="Обновить"
          >
            <RefreshCw size={18} strokeWidth={1.8} className={detailRefreshing ? "spin" : undefined} />
          </button>
        </div>

        {moodleUrl && (
          <div className="row gap-8 wrap">
            {selected.course_url && (
              <button
                type="button"
                className="btn btn-ghost small-btn course-btn"
                onClick={() => openExternal(selected.course_url)}
              >
                <ExternalLink size={14} strokeWidth={1.8} />
                <span>Курс в Moodle</span>
              </button>
            )}
            {selected.grade_url && (
              <button
                type="button"
                className="btn btn-ghost small-btn course-btn"
                onClick={() => openExternal(selected.grade_url)}
              >
                <ExternalLink size={14} strokeWidth={1.8} />
                <span>Журнал в Moodle</span>
              </button>
            )}
          </div>
        )}

        {detailErr && <ErrorBox message={detailErr} onRetry={() => void loadDetails(selected.course_id)} />}
        {!detailErr && details === null && <Spinner label="Загружаю оценки курса…" />}
        {!detailErr && details?.length === 0 && (
          <Empty
            icon={<Award size={34} strokeWidth={1.4} />}
            title="Элементов оценки пока нет"
            text="Откройте курс в Moodle, чтобы посмотреть подробности."
          />
        )}

        {details && details.length > 0 && (
          <Glass className="grades-card">
            <div className="grade-detail-list">
              {details.map((item) => {
                const isTotal = item.item_type === "course";
                const clickable = !!item.url;
                const val = item.grade && item.grade !== "-"
                  ? (item.grade_max ? `${item.grade} / ${item.grade_max}` : item.grade)
                  : "—";
                return (
                  <div
                    key={item.id}
                    className={`grade-detail-row${isTotal ? " is-total" : ""}${clickable ? " grades-row-link" : ""}`}
                    role={clickable ? "button" : undefined}
                    tabIndex={clickable ? 0 : undefined}
                    onClick={() => clickable && openExternal(item.url)}
                    onKeyDown={(e) => clickable && e.key === "Enter" && openExternal(item.url)}
                  >
                    <div className="row between gap-10">
                      <div className="grades-course grow">
                        <span className={`grades-course-name${isTotal ? " strong" : ""}`}>{item.name}</span>
                        {clickable && <ExternalLink size={13} strokeWidth={1.8} className="grades-ext" />}
                      </div>
                      <div className="col grade-detail-val">
                        <span className={`grades-val${item.grade && item.grade !== "-" ? " has-grade" : " muted"}`}>
                          {val}
                        </span>
                        {item.percentage && <span className="muted tiny">{item.percentage}</span>}
                      </div>
                    </div>
                    {item.feedback && <div className="grade-feedback muted tiny">{item.feedback}</div>}
                  </div>
                );
              })}
            </div>
          </Glass>
        )}
      </div>
    );
  }

  return (
    <div className="page pad-top">
      <div className="sub-head">
        <button type="button" className="icon-btn" onClick={onBack} aria-label="Назад">
          <ArrowLeft size={20} strokeWidth={1.8} />
        </button>
        <h2 className="grow ellipsis">Оценки</h2>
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

      {err && <ErrorBox message={err} onRetry={load} />}
      {!err && items === null && <Spinner label="Загружаю оценки…" />}
      {!err && items?.length === 0 && (
        <Empty
          icon={<Award size={34} strokeWidth={1.4} />}
          title="Оценок пока нет"
          text="Когда преподаватели выставят оценки в Moodle, они появятся здесь."
        />
      )}

      {items && items.length > 0 && (
        <Glass className="grades-card">
          <table className="grades-table">
            <thead>
              <tr>
                <th>Курс</th>
                <th className="grades-col-val">Оценка</th>
              </tr>
            </thead>
            <tbody>
              {items.map((g) => (
                <tr
                  key={g.course_id}
                  className="grades-row-link"
                  onClick={() => openCourse(g)}
                >
                  <td>
                    <div className="grades-course">
                      <span className="grades-course-name">{g.course_name}</span>
                    </div>
                  </td>
                  <td className="grades-col-val">
                    <div className="row gap-6 grade-cell-end">
                      <span className={`grades-val${g.grade && g.grade !== "-" ? " has-grade" : " muted"}`}>
                        {g.grade || "—"}
                      </span>
                      <ChevronRight size={15} strokeWidth={1.8} className="muted" />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Glass>
      )}
    </div>
  );
}
