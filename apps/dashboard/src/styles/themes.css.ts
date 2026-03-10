import { createTheme } from "@vanilla-extract/css";
import { themeVars } from "./themeContract.css";

export const semanticTokens = {
  color: {
    bg: {
      canvas: "#000000",
      surface: "#111111",
      surfaceHover: "#141414",
      header: "#111111",
      successSubtle: "#0f2a16",
      dangerSubtle: "#2a1010",
      toast: {
        default: "#111111",
        success: "#001a00",
        danger: "#1a0000",
      },
    },
    border: {
      subtle: "#222222",
      success: "#1f6f3d",
      danger: "#7a2e2e",
      toastSuccess: "#004400",
      toastDanger: "#440000",
    },
    text: {
      primary: "#f5f5f5",
      muted: "#888888",
      success: "#66ff66",
      danger: "#ff6666",
    },
    brand: {
      solid: "#005bb4",
      focus: "#0073e6",
    },
    status: {
      success: "#38a169",
      danger: "#e53e3e",
    },
  },
  radius: {
    md: "0.375rem",
    lg: "0.5rem",
  },
} as const;

export const darkThemeClass = createTheme(themeVars, semanticTokens);
