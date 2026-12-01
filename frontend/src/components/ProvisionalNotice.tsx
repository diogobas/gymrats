/** A saved snapshot of an unfinished month, shared by public and admin views. */
export function ProvisionalNotice({ info, season = false }: {
  info: { provisional?: boolean; data_through?: string; partial_day?: boolean };
  season?: boolean;
}) {
  if (!info.provisional) return null;
  const cutoff = info.data_through?.split("-").reverse().join("/");
  return <p className="note provisional-notice" role="status">
    <strong>{season ? "Acumulado provisório" : "Resultado parcial"}</strong>
    {cutoff && ` · dados até ${cutoff}.`} {info.partial_day && "O último dia do recorte está parcial."}
  </p>;
}
