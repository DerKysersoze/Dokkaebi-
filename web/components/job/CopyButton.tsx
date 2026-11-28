"use client";

import { useRef, useState } from "react";

/** Small copy-to-clipboard button with a "copied ✓" flash (clipboard API + fallback). */
export function CopyButton({
  text,
  label,
  className = "",
  title,
}: {
  text: string;
  label: string;
  className?: string;
  title?: string;
}) {
  const [ok, setOk] = useState(false);
  const timer = useRef<number | null>(null);

  function copy() {
    const done = () => {
      setOk(true);
      if (timer.current) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setOk(false), 1300);
    };
    const fallback = () => {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch {}
      ta.remove();
      done();
    };
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  }

  return (
    <button onClick={copy} title={title || `Copy: ${label}`} className={className}>
      {ok ? "copied ✓" : label}
    </button>
  );
}
