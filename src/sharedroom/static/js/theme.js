// Apply the saved theme before CSS paints; credentials never enter localStorage.
try {
  const saved = localStorage.getItem('sharedroom-theme');
  if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved;
} catch {
  // The default dark theme remains usable when browser storage is unavailable.
}
