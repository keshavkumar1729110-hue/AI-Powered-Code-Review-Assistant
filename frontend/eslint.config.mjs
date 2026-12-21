import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = [
  { ignores: [".next/**", "out/**", "build/**", "next-env.d.ts"] },
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      // Standard async fetch-on-mount and localStorage hydration effects run without React Compiler
      "react-hooks/set-state-in-effect": "off",
    },
  },
];

export default eslintConfig;
