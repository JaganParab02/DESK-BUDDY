import tseslint from "typescript-eslint";
export default tseslint.config(
  {
    ignores: [
      "dist/**",
      "node_modules/**",
      "test-results/**",
      "src/api/schema.ts",
    ],
  },
  ...tseslint.configs.recommended,
);
