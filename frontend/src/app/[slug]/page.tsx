import PlaceholderPage from "@/components/PlaceholderPage";
import { DASHBOARD_ROUTES, DEDICATED_ROUTE_HREFS, routeLabel } from "@/lib/routes";

type PageProps = {
  params: Promise<{ slug: string }>;
};

export function generateStaticParams() {
  return DASHBOARD_ROUTES.filter(
    (route) => route.href !== "/" && !DEDICATED_ROUTE_HREFS.has(route.href),
  ).map((route) => ({
    slug: route.href.slice(1),
  }));
}

export default async function DashboardSlugPage({ params }: PageProps) {
  const { slug } = await params;
  const pathname = `/${slug}`;
  return <PlaceholderPage title={routeLabel(pathname)} />;
}
