import { SubscriptionsPage } from "@/features/subscriptions/subscriptions-page";
export default async function Page({ searchParams }: { searchParams: Promise<{ client_id?: string }> }) { const params = await searchParams; return <SubscriptionsPage initialClientId={params.client_id} />; }
