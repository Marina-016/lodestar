// Shared DOM vocabulary; state and lifecycle stay with their owning controllers.
export const $ = selector => document.querySelector(selector);
export const icon = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
