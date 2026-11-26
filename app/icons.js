const paths = {
  server: 'M4 4h16v7H4zM4 13h16v7H4zM8 7.5h.01M8 16.5h.01M12 7.5h5M12 16.5h5',
  bolt: 'M13 2 5 13h6l-1 9 9-12h-6z',
  drop: 'M12 3c3 5 7 8 7 12a7 7 0 0 1-14 0c0-4 4-7 7-12z',
  spiral: 'M12 12c2-2 5 2 2 4-5 3-10-4-5-8 7-5 14 2 11 8-4 9-18 6-18-4',
  pick: 'm5 20 12-12M4 8c5-5 12-5 16 3M14 6l5 5',
  flame: 'M12 3c0 5 6 6 6 12a6 6 0 1 1-12 0c0-3 3-5 3-7 2 1 3 3 3 4 2-3 1-5 0-9z',
  buildings: 'M3 21V10h6v11M9 21V4h8v17M17 21v-9h4v9M2 21h20M12 8h2m-2 4h2m-2 4h2',
  wind: 'M3 8h13a2 2 0 1 0-2-2M3 12h17a2 2 0 1 1-2 2M3 16h9a2 2 0 1 1-2 2',
  plant: 'M12 21v-9M12 14C5 14 3 10 3 5c5 0 9 3 9 9zM12 12c0-5 4-8 9-8 0 5-3 8-9 8z',
  sun: 'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0z',
  slope: 'M3 19h18V6L3 19zm6 0a6 6 0 0 0-1.5-4',
};

export function icon(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[name]}" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}
