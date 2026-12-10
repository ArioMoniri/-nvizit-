import type { Preview, ReactRenderer } from "@storybook/react-vite";
import { withThemeByDataAttribute } from "@storybook/addon-themes";
import "../src/tokens.css";

const preview: Preview = {
  parameters: {
    layout: "padded",
    controls: { expanded: true },
    a11y: { test: "error" },
    backgrounds: { disable: true },
  },
  globalTypes: {
    module: {
      description: "Module accent",
      toolbar: { title: "Modül", items: ["patient", "clinician", "ops"], dynamicTitle: true },
    },
  },
  initialGlobals: { module: "patient" },
  decorators: [
    (Story, ctx) => {
      document.documentElement.setAttribute("data-module", String(ctx.globals.module ?? "patient"));
      document.documentElement.lang = "tr";
      return <Story />;
    },
    withThemeByDataAttribute<ReactRenderer>({
      themes: { light: "light", dark: "dark" },
      defaultTheme: "light",
      attributeName: "data-theme",
    }),
  ],
};

export default preview;
