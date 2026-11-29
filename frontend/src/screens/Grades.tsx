import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, Award, ExternalLink, RefreshCw } from "lucide-react";
import { api, ApiError } from "../api";
import type { CourseGrade } from "../api";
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
              {items.map((g) => {
                const targetUrl = g.course_url || g.grade_url;
                return (
                  <tr
                    key={g.course_id}
                    className={targetUrl ? "grades-row-link" : undefined}
                    onClick={() => targetUrl && openExternal(targetUrl)}
                  >
                    <td>
                      <div className="grades-course">
                        <span className="grades-course-name">{g.course_name}</span>
                        {targetUrl && <ExternalLink size={13} strokeWidth={1.8} className="grades-ext" />}
                      </div>
                    </td>
                    <td className="grades-col-val">
                      <span className={`grades-val${g.grade && g.grade !== "-" ? " has-grade" : " muted"}`}>
                        {g.grade || "—"}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Glass>
      )}
    </div>
  );
}
