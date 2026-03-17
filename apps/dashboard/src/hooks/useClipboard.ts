import { useCallback, useState } from "react";

export function useClipboard(text: string, timeout = 2000) {
  const [hasCopied, setHasCopied] = useState(false);

  const onCopy = useCallback(() => {
    navigator.clipboard.writeText(text).then(() => {
      setHasCopied(true);
      setTimeout(() => setHasCopied(false), timeout);
    });
  }, [text, timeout]);

  return { hasCopied, onCopy };
}
