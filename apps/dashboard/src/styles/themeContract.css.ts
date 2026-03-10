import { createThemeContract } from "@vanilla-extract/css";

export const themeVars = createThemeContract({
  color: {
    bg: {
      canvas: null,
      surface: null,
      surfaceHover: null,
      header: null,
      successSubtle: null,
      dangerSubtle: null,
      toast: {
        default: null,
        success: null,
        danger: null,
      },
    },
    border: {
      subtle: null,
      success: null,
      danger: null,
      toastSuccess: null,
      toastDanger: null,
    },
    text: {
      primary: null,
      muted: null,
      success: null,
      danger: null,
    },
    brand: {
      solid: null,
      focus: null,
    },
    status: {
      success: null,
      danger: null,
    },
  },
  radius: {
    md: null,
    lg: null,
  },
});
