"use client";

import { useLayoutEffect, useState } from "react";
import styles from "./WorkSections.module.css";

export function WorkSections() {
  const [details, setDetails] = useState(false);

  // Next.js が遷移元を Activity で隠すときに、次回の目次への復帰に備える。
  useLayoutEffect(() => () => setDetails(false), []);

  return (
    <div className={styles.switcher} data-details={details}>
      <button type="button" aria-pressed={!details} onClick={() => setDetails(false)}>目次</button>
      <button type="button" aria-pressed={details} onClick={() => setDetails(true)}>詳細</button>
    </div>
  );
}
