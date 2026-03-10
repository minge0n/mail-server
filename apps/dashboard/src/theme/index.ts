import { extendTheme } from "@chakra-ui/react";

const theme = extendTheme({
  colors: {
    brand: {
      50: "#e6f2ff",
      100: "#b3d9ff",
      200: "#80bfff",
      300: "#4da6ff",
      400: "#1a8cff",
      500: "#0073e6",
      600: "#005bb4",
      700: "#004282",
      800: "#002a50",
      900: "#00111f",
    },
  },
  config: {
    initialColorMode: "light",
    useSystemColorMode: false,
  },
  components: {
    Table: {
      defaultProps: {
        size: "sm",
      },
      baseStyle: {
        th: {
          fontSize: "xs",
          textTransform: "uppercase",
          letterSpacing: "wider",
          py: 2,
          px: 3,
        },
        td: {
          py: 1.5,
          px: 3,
          fontSize: "sm",
          lineHeight: "short",
        },
      },
      sizes: {
        sm: {
          th: { px: 3, py: 2, fontSize: "xs" },
          td: { px: 3, py: 1.5, fontSize: "sm" },
        },
      },
    },
    Input: {
      defaultProps: {
        size: "sm",
      },
    },
    NumberInput: {
      defaultProps: {
        size: "sm",
      },
    },
    Select: {
      defaultProps: {
        size: "sm",
      },
    },
    Textarea: {
      defaultProps: {
        size: "sm",
      },
    },
    Button: {
      defaultProps: {
        size: "sm",
      },
      variants: {
        dense: {
          h: "28px",
          minW: "28px",
          fontSize: "xs",
          px: 2,
        },
        toolbar: {
          h: "32px",
          fontSize: "sm",
          px: 3,
          borderRadius: "md",
          fontWeight: "medium",
        },
      },
    },
    Badge: {
      baseStyle: {
        fontSize: "xs",
        px: 1.5,
        py: 0.5,
        borderRadius: "sm",
      },
    },
    FormLabel: {
      baseStyle: {
        fontSize: "sm",
        mb: 1,
        fontWeight: "medium",
      },
    },
    Modal: {
      baseStyle: {
        header: {
          fontSize: "md",
          pb: 2,
        },
        body: {
          py: 3,
        },
      },
    },
    Tabs: {
      baseStyle: {
        tab: {
          fontSize: "sm",
          py: 2,
        },
      },
    },
    Heading: {
      sizes: {
        lg: { fontSize: "xl" },
        md: { fontSize: "md" },
        sm: { fontSize: "sm" },
      },
    },
  },
  space: {
    dense: "0.375rem",
  },
});

export default theme;
