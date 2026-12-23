import InvestigationWorkspace from "./InvestigationWorkspace";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  Database,
  Upload,
  RefreshCw,
  Truck,
  Star,
  Layers3,
  Package,
  AlertTriangle,
  CheckCircle2,
  Wifi,
  WifiOff,
} from "lucide-react";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
} from "recharts";

const API = "http://localhost:8000/api/v1";

type Dataset = {
  name: string;
  rows: number;
  columns: string[];
};

type Overview = {
  tables: Dataset[];
  total_rows: number;
};

type DeliveryRow = {
  delivery_group: string;
  order_count: number;
  average_delivery_days: number;
  average_delay_days: number;
  late_order_percentage: number;
};

type DeliveryResponse = {
  available: boolean;
  rows: DeliveryRow[];
  definition: {
    population: string;
    delay: string;
    on_time: string;
    average_delivery_days: string;
    limitation: string;
  };
};

type ReviewDistribution = {
  review_score: number;
  review_records: number;
  reviewed_orders: number;
  review_percentage: number;
};

type DeliveryReview = {
  delivery_group: string;
  review_records: number;
  reviewed_orders: number;
  average_review_score: number;
  low_rating_reviews: number;
  low_rating_percentage: number;
};

type ReviewResponse = {
  available: boolean;
  summary: {
    total_review_records: number;
    reviewed_orders: number;
    average_review_score: number;
    low_rating_reviews: number;
    low_rating_percentage: number;
  };
  distribution: ReviewDistribution[];
  delivery_comparison: DeliveryReview[];
  definitions: {
    low_rating: string;
    review_record: string;
    reviewed_order: string;
    limitation: string;
  };
};

type Seller = {
  seller_id: string;
  seller_city: string;
  seller_state: string;
  review_seller_associations: number;
  reviewed_orders: number;
  average_review_score: number;
  low_rating_associations: number;
  low_rating_percentage: number;
};

type SellerResponse = {
  available: boolean;
  minimum_reviewed_orders: number;
  seller_count: number;
  top_low_rating_sellers: Seller[];
  definitions: {
    low_rating: string;
    review_seller_association: string;
    reviewed_orders: string;
    limitation: string;
  };
};

type Category = {
  category: string;
  review_category_associations: number;
  reviewed_orders: number;
  average_review_score: number;
  low_rating_associations: number;
  low_rating_percentage: number;
};

type CategoryResponse = {
  available: boolean;
  minimum_reviewed_orders: number;
  category_count: number;
  highest_low_rating_categories: Category[];
  definitions: {
    low_rating: string;
    review_category_association: string;
    reviewed_orders: string;
    limitation: string;
  };
};

type DashboardData = {
  overview: Overview;
  delivery: DeliveryResponse;
  reviews: ReviewResponse;
  sellers: SellerResponse;
  categories: CategoryResponse;
};

const EMPTY_DATA: DashboardData = {
  overview: { tables: [], total_rows: 0 },
  delivery: { available: false, rows: [], definition: {
    population: "", delay: "", on_time: "",
    average_delivery_days: "", limitation: "",
  }},
  reviews: {
    available: false,
    summary: {
      total_review_records: 0,
      reviewed_orders: 0,
      average_review_score: 0,
      low_rating_reviews: 0,
      low_rating_percentage: 0,
    },
    distribution: [],
    delivery_comparison: [],
    definitions: {
      low_rating: "", review_record: "",
      reviewed_order: "", limitation: "",
    },
  },
  sellers: {
    available: false,
    minimum_reviewed_orders: 100,
    seller_count: 0,
    top_low_rating_sellers: [],
    definitions: {
      low_rating: "", review_seller_association: "",
      reviewed_orders: "", limitation: "",
    },
  },
  categories: {
    available: false,
    minimum_reviewed_orders: 100,
    category_count: 0,
    highest_low_rating_categories: [],
    definitions: {
      low_rating: "", review_category_association: "",
      reviewed_orders: "", limitation: "",
    },
  },
};

const COLORS = ["#f16d75", "#f5a45d", "#e9c46a", "#62b6a6", "#54a8d8"];

const number = (value: number) =>
  new Intl.NumberFormat("en-IN").format(value);

const percent = (value: number) => `${value.toFixed(2)}%`;

const displayGroup = (value: string) =>
  value.replace("1â3", "1–3").replace("4â7", "4–7");

async function fetchJSON<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`API request failed (${response.status}): ${url}`);
  }
  return response.json() as Promise<T>;
}

export default function App() {
  const [data, setData] = useState<DashboardData>(EMPTY_DATA);
  const [health, setHealth] = useState<"checking" | "connected" | "offline">("checking");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      await fetchJSON<{ status?: string }>(`${API}/health`);

      const [overview, delivery, reviews, sellers, categories] =
        await Promise.all([
          fetchJSON<Overview>(`${API}/analytics/overview`),
          fetchJSON<DeliveryResponse>(`${API}/analytics/delivery-performance`),
          fetchJSON<ReviewResponse>(`${API}/analytics/review-drivers`),
          fetchJSON<SellerResponse>(`${API}/analytics/seller-performance`),
          fetchJSON<CategoryResponse>(`${API}/analytics/category-performance`),
        ]);

      setData({ overview, delivery, reviews, sellers, categories });
      setHealth("connected");
      setError("");
    } catch (err) {
      setHealth("offline");
      setError(err instanceof Error ? err.message : "Could not connect to backend.");
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function loadOlist() {
    setBusy(true);
    setMessage("");
    setError("");

    try {
      const response = await fetch(`${API}/datasets/olist/load`, {
        method: "POST",
      });
      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || "Dataset loading failed.");
      }

      setMessage(`Loaded ${result.loaded.length} Olist tables successfully.`);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Dataset loading failed.");
    } finally {
      setBusy(false);
    }
  }

  async function uploadFile(file?: File) {
    if (!file) return;

    const form = new FormData();
    form.append("file", file);

    setBusy(true);
    setMessage("");
    setError("");

    try {
      const response = await fetch(`${API}/datasets/upload`, {
        method: "POST",
        body: form,
      });
      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.detail || "CSV upload failed.");
      }

      setMessage(`Imported ${result.name}: ${number(result.rows)} rows.`);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV upload failed.");
    } finally {
      setBusy(false);
    }
  }

  const metrics = useMemo(() => {
    const deliveryRows = data.delivery.rows;
    const totalOrders = deliveryRows.reduce(
      (sum, row) => sum + row.order_count,
      0
    );

    const lateOrders = deliveryRows
      .filter((row) => row.delivery_group !== "On time or early")
      .reduce((sum, row) => sum + row.order_count, 0);

    const weightedDeliveryDays = totalOrders
      ? deliveryRows.reduce(
          (sum, row) => sum + row.average_delivery_days * row.order_count,
          0
        ) / totalOrders
      : 0;

    return {
      averageDeliveryDays: weightedDeliveryDays,
      lateRate: totalOrders ? (lateOrders / totalOrders) * 100 : 0,
      deliveredOrders: totalOrders,
    };
  }, [data.delivery.rows]);

  const deliveryChartData = data.delivery.rows.map((row) => ({
    ...row,
    delivery_group: displayGroup(row.delivery_group),
  }));

  const reviewChartData = data.reviews.distribution.map((row) => ({
    name: `${row.review_score} star`,
    records: row.review_records,
    percentage: row.review_percentage,
  }));

  const categoryChartData = data.categories.highest_low_rating_categories
    .slice(0, 8)
    .map((row) => ({
      name: row.category.replace(/_/g, " "),
      lowRating: row.low_rating_percentage,
      orders: row.reviewed_orders,
    }));

  return (
    <main className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="logo"><Activity size={21} /></div>
          <div>
            <b>InsightPilot</b>
            <small>Decision intelligence workspace</small>
          </div>
        </div>

        <div className="header-actions">
          <span className={`status ${health}`}>
            {health === "connected" ? <Wifi size={13} /> :
              health === "offline" ? <WifiOff size={13} /> : <Activity size={13} />}
            {health === "connected" ? "Backend connected" :
              health === "offline" ? "Backend unavailable" : "Checking backend"}
          </span>
          <button className="icon-button" onClick={() => void refresh()} title="Refresh analytics">
            <RefreshCw size={16} />
          </button>
        </div>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <p className="eyebrow">BUSINESS INVESTIGATION PLATFORM</p>
          <h1>Turn business data into<br /><em>defensible decisions.</em></h1>
          <p className="sub">
            Investigate real operational data, identify measurable patterns
            and explore evidence-backed business performance.
          </p>

          <div className="actions">
            <button onClick={loadOlist} disabled={busy || health !== "connected"}>
              <RefreshCw size={16} />
              {busy ? "Working..." : "Load Olist dataset"}
            </button>

            <label className="secondary">
              <Upload size={16} />
              Upload CSV
              <input
                type="file"
                accept=".csv"
                disabled={busy}
                onChange={(event) => {
                  void uploadFile(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />
            </label>
          </div>

          {message && <p className="message success-message">{message}</p>}
          {error && <p className="message error-message">{error}</p>}
        </div>

        <div className="hero-art">
          <div className="orb">IP</div>
          <div className="orbit orbit1" />
          <div className="orbit orbit2" />
        </div>
      </section>

      <div className="section-heading">
        <div>
          <p className="eyebrow">WAREHOUSE OVERVIEW</p>
          <h2>Business performance at a glance</h2>
        </div>
        <span className="data-period">Olist historical dataset · 2016–2018</span>
      </div>

      <section className="metrics">
        <Metric
          icon={<Database />}
          label="Analytical tables"
          value={number(data.overview.tables.length)}
          detail="Connected warehouse tables"
        />
        <Metric
          icon={<Layers3 />}
          label="Total records"
          value={number(data.overview.total_rows)}
          detail="Rows across all datasets"
        />
        <Metric
          icon={<Truck />}
          label="Average delivery time"
          value={data.delivery.available ? `${metrics.averageDeliveryDays.toFixed(1)} days` : "—"}
          detail="Purchase to actual delivery"
        />
        <Metric
          icon={<AlertTriangle />}
          label="Late delivery rate"
          value={data.delivery.available ? percent(metrics.lateRate) : "—"}
          detail={`${number(metrics.deliveredOrders)} dated delivered orders`}
        />
        <Metric
          icon={<Star />}
          label="Average review score"
          value={data.reviews.available ? `${data.reviews.summary.average_review_score.toFixed(2)} / 5` : "—"}
          detail="Delivered-order reviews"
        />
        <Metric
          icon={<AlertTriangle />}
          label="Low-rating share"
          value={data.reviews.available ? percent(data.reviews.summary.low_rating_percentage) : "—"}
          detail="Review score 1 or 2"
        />
        <Metric
          icon={<Package />}
          label="Qualified sellers"
          value={number(data.sellers.seller_count)}
          detail="At least 100 reviewed orders"
        />
        <Metric
          icon={<CheckCircle2 />}
          label="Qualified categories"
          value={number(data.categories.category_count)}
          detail="At least 100 reviewed orders"
        />
      </section>
      <InvestigationWorkspace />
      <section className="dashboard-grid">
        <div className="panel chart-panel">
          <PanelHeading
            eyebrow="LOGISTICS ANALYSIS"
            title="Delivery performance"
            description="Delivered orders grouped by delay against estimated date."
          />

          {data.delivery.available ? (
            <div className="chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={deliveryChartData} margin={{ top: 12, right: 8, left: 0, bottom: 8 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#263442" vertical={false} />
                  <XAxis dataKey="delivery_group" stroke="#8493a5" tick={{ fontSize: 10 }} />
                  <YAxis stroke="#8493a5" tick={{ fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{ background: "#172330", border: "1px solid #344658", borderRadius: 8 }}
                    formatter={(value) => [number(Number(value)), "Orders"]}
                  />
                  <Bar dataKey="order_count" name="Orders" fill="#61cbb2" radius={[5, 5, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState text="Delivery analytics are not available." />}
          <p className="notice">
            {data.delivery.definition.limitation}
          </p>
        </div>

        <div className="panel chart-panel">
          <PanelHeading
            eyebrow="CUSTOMER EXPERIENCE"
            title="Review score distribution"
            description="Distribution of review records across the five-star scale."
          />

          {data.reviews.available ? (
            <>
              <div className="chart pie-chart">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={reviewChartData}
                      dataKey="records"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={65}
                      outerRadius={100}
                      paddingAngle={3}
                    >
                      {reviewChartData.map((entry, index) => (
                        <Cell key={entry.name} fill={COLORS[index]} />
                      ))}
                    </Pie>
                    <Tooltip
                      contentStyle={{ background: "#172330", border: "1px solid #344658", borderRadius: 8 }}
                      formatter={(value) => [number(Number(value)), "Review records"]}
                    />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="review-legend">
                {reviewChartData.map((row, index) => (
                  <div key={row.name}>
                    <span className="legend-dot" style={{ background: COLORS[index] }} />
                    <span>{row.name}</span>
                    <b>{row.percentage.toFixed(2)}%</b>
                  </div>
                ))}
              </div>
            </>
          ) : <EmptyState text="Review analytics are not available." />}
        </div>
      </section>

      <section className="panel">
        <PanelHeading
          eyebrow="DELIVERY AND CUSTOMER SATISFACTION"
          title="Does late delivery align with lower ratings?"
          description="Review outcomes grouped by actual delivery delay."
        />

        {data.reviews.delivery_comparison.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Delivery group</th>
                  <th>Review records</th>
                  <th>Reviewed orders</th>
                  <th>Average score</th>
                  <th>Low-rating reviews</th>
                  <th>Low-rating share</th>
                </tr>
              </thead>
              <tbody>
                {data.reviews.delivery_comparison.map((row) => (
                  <tr key={row.delivery_group}>
                    <td><b>{displayGroup(row.delivery_group)}</b></td>
                    <td>{number(row.review_records)}</td>
                    <td>{number(row.reviewed_orders)}</td>
                    <td>{row.average_review_score.toFixed(2)} / 5</td>
                    <td>{number(row.low_rating_reviews)}</td>
                    <td>
                      <span className={row.low_rating_percentage >= 30 ? "risk-value" : "normal-value"}>
                        {percent(row.low_rating_percentage)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState text="No delivery-review comparison is available." />}

        <p className="notice">
          {data.reviews.definitions.limitation}
        </p>
      </section>

      <section className="dashboard-grid">
        <div className="panel chart-panel">
          <PanelHeading
            eyebrow="CATEGORY INVESTIGATION"
            title="Categories with higher low-rating shares"
            description="Top eight categories, ranked by low-rating percentage."
          />

          {categoryChartData.length > 0 ? (
            <div className="chart tall-chart">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={categoryChartData} layout="vertical" margin={{ top: 5, right: 15, left: 20, bottom: 5 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#263442" horizontal={false} />
                  <XAxis type="number" stroke="#8493a5" tick={{ fontSize: 10 }} unit="%" />
                  <YAxis type="category" dataKey="name" width={125} stroke="#8493a5" tick={{ fontSize: 10 }} />
                  <Tooltip
                    contentStyle={{ background: "#172330", border: "1px solid #344658", borderRadius: 8 }}
                    formatter={(value) => [`${Number(value).toFixed(2)}%`, "Low-rating share"]}
                  />
                  <Bar dataKey="lowRating" fill="#e7a16b" radius={[0, 5, 5, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : <EmptyState text="Category analytics are not available." />}

          <p className="notice">{data.categories.definitions.limitation}</p>
        </div>

        <div className="panel">
          <PanelHeading
            eyebrow="SELLER INVESTIGATION"
            title="Seller performance"
            description="Sellers with the highest low-rating shares."
          />

          {data.sellers.top_low_rating_sellers.length > 0 ? (
            <div className="seller-list">
              {data.sellers.top_low_rating_sellers.slice(0, 8).map((seller, index) => (
                <div className="seller-row" key={seller.seller_id}>
                  <div className="seller-rank">{index + 1}</div>
                  <div className="seller-info">
                    <b>{seller.seller_city}, {seller.seller_state}</b>
                    <small>{number(seller.reviewed_orders)} reviewed orders</small>
                  </div>
                  <div className="seller-score">
                    <b className="risk-value">{percent(seller.low_rating_percentage)}</b>
                    <small>Low ratings</small>
                  </div>
                </div>
              ))}
            </div>
          ) : <EmptyState text="Seller analytics are not available." />}

          <p className="notice">{data.sellers.definitions.limitation}</p>
        </div>
      </section>

      <section className="panel">
        <PanelHeading
          eyebrow="DATA CATALOG"
          title="Connected datasets"
          description="Tables currently available in the analytical warehouse."
        />

        {data.overview.tables.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Dataset</th><th>Rows</th><th>Columns</th></tr>
              </thead>
              <tbody>
                {data.overview.tables.map((table) => (
                  <tr key={table.name}>
                    <td><b>{table.name}</b></td>
                    <td>{number(table.rows)}</td>
                    <td>{table.columns.length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <EmptyState text="No datasets loaded yet. Load Olist or upload a CSV." />}
      </section>

      <footer>
        <b>InsightPilot</b> · Evidence-grounded business intelligence ·
        Historical Olist data, 2016–2018
      </footer>
    </main>
  );
}

function Metric({
  icon,
  label,
  value,
  detail,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <div className="metric">
      <div className="metric-icon">{icon}</div>
      <div className="metric-content">
        <small>{label}</small>
        <strong>{value}</strong>
        <span>{detail}</span>
      </div>
    </div>
  );
}

function PanelHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <div className="panel-head">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h2>{title}</h2>
        <p className="panel-description">{description}</p>
      </div>
    </div>
  );
}

function EmptyState({ text }: { text: string }) {
  return (
    <div className="empty">
      <Database size={28} />
      <p>{text}</p>
    </div>
  );
}