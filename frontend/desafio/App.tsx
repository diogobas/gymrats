import { MonthView } from "../src/components/MonthView";
import { SeasonView } from "../src/components/SeasonView";
import { Empty, Failure, Loading } from "../src/components/Status";
import { YearPicker } from "../src/components/YearPicker";
import { source } from "../src/data/current";
import { formatTimestamp } from "../src/format";
import { monthHref, selectedYear } from "../src/navigation";
import { useRoute, type Route } from "./router";
import type { IndexDocument } from "../src/types";
import { useAsync } from "../src/useAsync";

function Results({ index, route }: { index: IndexDocument; route: Route }) {
  if (index.years.length === 0) return <Empty>Nenhum resultado publicado.</Empty>;
  const year = selectedYear(index, route);
  const month = route.view === "month" ? route.month ?? index.latest_month ?? "" : "";
  return (
    <>
      <YearPicker index={index} year={year} view={route.view} />
      {year === null || !index.years.includes(year)
        ? <Empty>Esse ano não tem resultados publicados. Escolha outro ano.</Empty>
        : route.view === "season"
          ? <SeasonView key={year} year={year} />
          : <MonthView key={month} index={index} month={month} />}
    </>
  );
}

export function App() {
  const route = useRoute();
  const index = useAsync(() => source.index(), []);
  const data = index.status === "ready" ? index.value : undefined;
  const selected = data ? selectedYear(data, route) : null;
  const year = data && selected !== null && data.years.includes(selected)
    ? selected : data?.latest_year ?? null;
  return (
    <div className="app">
      <header className="header">
        <span className="header__brand">
          <img src="/apple-touch-icon.png" className="header__logo" alt="" width={32} height={32} />
          {data?.challenge_name ?? "Desafio GymRats"}
        </span>
        <nav className="tabs" aria-label="Seções">
          <a href={data && year !== null ? monthHref(data, year) : "#/"}
            className={route.view === "month" ? "is-current" : undefined}
            aria-current={route.view === "month" ? "page" : undefined}>Mês</a>
          <a href={year === null ? "#/ano" : `#/ano/${year}`}
            className={route.view === "season" ? "is-current" : undefined}
            aria-current={route.view === "season" ? "page" : undefined}>Ano</a>
        </nav>
      </header>
      <main>
        {index.status === "loading" && <Loading what="a classificação" />}
        {index.status === "error" && <Failure error={index.error} />}
        {data && <Results index={data} route={route} />}
      </main>
      <footer className="footer">
        {data?.generated_at && <p>Apurado em {formatTimestamp(data.generated_at)}</p>}
        <p>Menor soma de posições lidera.</p>
      </footer>
    </div>
  );
}
