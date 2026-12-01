export const firstCollectionYear = 2026;

export function monthOptions(now = new Date()): { month: string; provisional: boolean }[] {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Toronto", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(now);
  const part = (type: string) => parts.find(value => value.type === type)!.value;
  const current = `${part("year")}-${part("month")}`;
  const count = (Number(part("year")) - firstCollectionYear) * 12
    + Number(part("month")) - (Number(part("day")) === 1 ? 1 : 0);
  return Array.from({ length: count }, (_, i) => {
    const month = `${firstCollectionYear + Math.floor(i / 12)}-${String(i % 12 + 1).padStart(2, "0")}`;
    return { month, provisional: month === current };
  });
}
