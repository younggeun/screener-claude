export const won = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+$)/g, ",");
