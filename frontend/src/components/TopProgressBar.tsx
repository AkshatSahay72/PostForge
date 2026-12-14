import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { subscribeActiveRequests } from "../api";

export function TopProgressBar() {
  const location = useLocation();
  const [activeRequests, setActiveRequests] = useState(0);
  const [navigating, setNavigating] = useState(false);

  useEffect(() => subscribeActiveRequests(setActiveRequests), []);

  useEffect(() => {
    setNavigating(true);
    const id = window.setTimeout(() => setNavigating(false), 260);
    return () => window.clearTimeout(id);
  }, [location.pathname, location.search]);

  const active = navigating || activeRequests > 0;
  if (!active) return null;

  return (
    <div
      role="progressbar"
      aria-label="Loading"
      style={{
        position: "fixed",
        top: 0,
        left: 0,
        right: 0,
        height: 3,
        zIndex: 9999,
        background: "transparent",
        overflow: "hidden",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          height: "100%",
          width: "45%",
          background: "var(--primary)",
          animation: "pf-progress 1.1s ease-in-out infinite",
        }}
      />
    </div>
  );
}
