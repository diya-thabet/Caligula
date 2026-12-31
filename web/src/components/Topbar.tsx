import { Monitor, Moon, Scale, Sun, UserRound } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useUser } from "../hooks";

const THEME_KEY = "caligula.theme";

function readTheme(): string {
  try {
    return window.localStorage.getItem(THEME_KEY) ?? "system";
  } catch {
    return "system";
  }
}

function applyTheme(theme: string) {
  if (theme === "system") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", theme);
  try {
    window.localStorage.setItem(THEME_KEY, theme);
  } catch {
    /* the choice lasts this visit */
  }
}

export function Topbar() {
  const [user, setUser] = useUser();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(user ?? "");
  const [theme, setTheme] = useState(() => {
    const t = readTheme();
    applyTheme(t);
    return t;
  });
  const nextTheme = theme === "system" ? "dark" : theme === "dark" ? "light" : "system";
  const ThemeIcon = theme === "dark" ? Moon : theme === "light" ? Sun : Monitor;

  return (
    <header className="topbar">
      <Link to="/" className="brand">
        <span className="brand-mark" aria-hidden><Scale size={13} /></span>
        Caligula
      </Link>
      <span className="topbar-sep" aria-hidden />
      <span className="topbar-crumb">Investigation desk</span>
      <span className="spacer" />
      {editing ? (
        <form
          className="identity-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.trim()) {
              setUser(draft);
              setEditing(false);
            }
          }}
        >
          <label className="small muted" htmlFor="acting-as">Acting as</label>
          <input
            id="acting-as"
            className="input"
            autoFocus
            value={draft}
            placeholder="Your name and role"
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Escape" && setEditing(false)}
          />
          <button className="btn primary" type="submit">Save</button>
          <button className="btn ghost" type="button" onClick={() => setEditing(false)}>Cancel</button>
        </form>
      ) : (
        <button
          className={`identity-btn ${user ? "" : "unset"}`}
          onClick={() => {
            setDraft(user ?? "");
            setEditing(true);
          }}
          title="Recorded in the ledger with every decision"
        >
          <UserRound size={13} /> {user ?? "Set your name"}
        </button>
      )}
      <button
        className="btn ghost small"
        aria-label={`Theme: ${theme}`}
        title={`Theme: ${theme}`}
        onClick={() => {
          applyTheme(nextTheme);
          setTheme(nextTheme);
        }}
      >
        <ThemeIcon size={14} /> {theme}
      </button>
    </header>
  );
}
