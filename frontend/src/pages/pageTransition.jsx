import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import "../styles/pageTransition.css";

/*
 * PageTransition — wraps a page so it enters with the shared animation and
 * leaves with an exit animation before the route actually changes.
 *
 *   export default function MyPage() {
 *     return <PageTransition><MyPageContent /></PageTransition>;
 *   }
 *
 * Inside the page:
 *   - <TransitionLink to="/register">   instead of <Link>
 *   - const go = useTransitionNavigate();  go("/register/success")  instead of navigate(...)
 *
 * The background colour (bg-bg2) is painted HERE, so every page that uses this
 * wrapper has exactly the same, never-animating background.
 *
 * Direction: forward navigation slides up, going back slides down. The browser
 * back button is detected automatically (navigation type POP).
 */

const EXIT_MS = 340;

const TransitionContext = createContext(null);

// the very first page load should always animate "forward", even though its navigation type is POP
let firstPaint = true;

function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

export function PageTransition({ children, className = "" }) {
  const navigate = useNavigate();
  const location = useLocation();
  const navType = useNavigationType();
  const [phase, setPhase] = useState("enter");
  const timer = useRef(null);
  const leaving = useRef(false);

  const [dir] = useState(() => {
    if (firstPaint) return "forward";
    if (location.state?.qfDir) return location.state.qfDir;
    return navType === "POP" ? "back" : "forward";
  });

  useEffect(() => {
    firstPaint = false;
    return () => clearTimeout(timer.current);
  }, []);

  const go = useCallback(
    (to, { direction = "forward", replace = false, state } = {}) => {
      if (leaving.current) return; // ignore double taps while the exit animation plays
      const nextState = { ...(state || {}), qfDir: direction };
      if (prefersReducedMotion()) {
        navigate(to, { replace, state: nextState });
        return;
      }
      leaving.current = true;
      setPhase("exit");
      timer.current = setTimeout(() => navigate(to, { replace, state: nextState }), EXIT_MS);
    },
    [navigate]
  );

  const value = useMemo(() => ({ go }), [go]);

  return (
    <TransitionContext.Provider value={value}>
      <div className="pt-dots min-h-[100dvh] overflow-x-hidden bg-bg2">
        <div className={`pt-stage ${className}`} data-phase={phase} data-dir={dir}>
          {children}
        </div>
      </div>
    </TransitionContext.Provider>
  );
}

/** navigate with the exit animation; falls back to a plain navigate outside <PageTransition> */
export function useTransitionNavigate() {
  const ctx = useContext(TransitionContext);
  const navigate = useNavigate();
  return useCallback(
    (to, opts = {}) => {
      if (ctx) ctx.go(to, opts);
      else navigate(to, { replace: opts.replace, state: opts.state });
    },
    [ctx, navigate]
  );
}

/** drop-in <Link> that plays the exit animation (ctrl/cmd/middle-click still open a new tab as usual) */
export function TransitionLink({ to, direction = "forward", onClick, ...rest }) {
  const go = useTransitionNavigate();
  return (
    <Link
      to={to}
      {...rest}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        if (rest.target && rest.target !== "_self") return;
        e.preventDefault();
        go(to, { direction });
      }}
    />
  );
}

export default PageTransition;