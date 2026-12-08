import { useEffect, useState } from "react";

/**
 * Counts up while a slow action (mainly model thinking) is in flight.
 * A ticking number tells the user the request is alive far better than a
 * spinner alone, and it is cheap: one interval per mounted indicator.
 */
export default function ElapsedSeconds() {
  const [seconds, setSeconds] = useState(0);

  useEffect(() => {
    const timer = window.setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, []);

  if (seconds < 1) return null;
  return <span className="elapsed"> · 已用 {seconds}s</span>;
}