/** Tailwind + DaisyUI : seules les classes présentes dans les templates sont générées. */
module.exports = {
  content: ["./app/web/templates/**/*.html"],
  plugins: [require("daisyui")],
  daisyui: { themes: ["light", "dark"], logs: false },
};
