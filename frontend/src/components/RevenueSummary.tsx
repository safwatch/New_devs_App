import React, { useEffect, useState } from 'react';
import { SecureAPI } from '../lib/secureApi';

interface RevenueData {
    property_id: string;
    property_name?: string;
    timezone?: string;
    month?: number | null;
    year?: number | null;
    total_revenue: string | number;
    total_revenue_cents?: number;
    currency: string;
    reservations_count: number;
}

interface RevenueSummaryProps {
    propertyId?: string;
    month?: number;
    year?: number;
    showRaw?: boolean;
}

function formatExactCurrency(data: RevenueData): string {
    if (typeof data.total_revenue_cents === 'number' && Number.isInteger(data.total_revenue_cents)) {
        const negative = data.total_revenue_cents < 0;
        const absCents = Math.abs(data.total_revenue_cents);
        const whole = Math.floor(absCents / 100);
        const cents = (absCents % 100).toString().padStart(2, '0');
        return `${negative ? '-' : ''}${whole.toLocaleString('en-US')}.${cents}`;
    }

    const raw = String(data.total_revenue ?? '0.00').trim();
    const [intPart = '0', decPart = '00'] = raw.split('.');
    const wholeNum = Number(intPart);
    const formattedWhole = Number.isFinite(wholeNum) ? wholeNum.toLocaleString('en-US') : intPart;
    const paddedDec = (decPart + '00').slice(0, 2);
    return `${formattedWhole}.${paddedDec}`;
}

export const RevenueSummary: React.FC<RevenueSummaryProps> = ({
    propertyId = 'prop-001',
    month,
    year,
    showRaw,
}) => {
    const [data, setData] = useState<RevenueData | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState('');

    useEffect(() => {
        let active = true;

        const fetchRevenue = async () => {
            setLoading(true);
            setError('');
            try {
                const response = await SecureAPI.getDashboardSummary(propertyId, {
                    month,
                    year,
                });
                if (!active) return;
                setData(response);
            } catch (err) {
                if (!active) return;
                setError('Failed to load revenue data');
                setData(null);
                console.error(err);
            } finally {
                if (active) setLoading(false);
            }
        };

        if (propertyId) {
            fetchRevenue();
        }

        return () => {
            active = false;
        };
    }, [propertyId, month, year]);

    if (loading) {
        return (
            <div className="bg-white p-6 rounded-xl shadow-sm border border-gray-200">
                <div className="animate-pulse space-y-4">
                    <div className="h-4 bg-gray-100 rounded w-1/4"></div>
                    <div className="h-8 bg-gray-100 rounded w-1/2"></div>
                    <div className="flex gap-4 pt-4">
                        <div className="h-12 bg-gray-100 rounded flex-1"></div>
                        <div className="h-12 bg-gray-100 rounded flex-1"></div>
                    </div>
                </div>
            </div>
        );
    }

    if (error) return <div className="p-4 text-red-500 bg-red-50 rounded-lg">{error}</div>;
    if (!data) return null;

    const formattedTotal = formatExactCurrency(data);

    return (
        <div className="bg-white rounded-xl shadow-sm border border-gray-200 overflow-hidden hover:shadow-md transition-shadow duration-300">
            {showRaw && (
                <div className="p-3 bg-gray-50 text-xs font-mono border-b border-gray-100 overflow-auto max-h-32">
                    <strong className="block mb-1 text-gray-500 uppercase tracking-wider text-[10px]">Raw API Response</strong>
                    <pre className="text-gray-700">{JSON.stringify(data, null, 2)}</pre>
                </div>
            )}

            <div className="p-6">
                <div className="flex items-center justify-between mb-6">
                    <div>
                        <h2 className="text-sm font-medium text-gray-500 uppercase tracking-wide">Total Revenue</h2>
                        <div className="flex items-baseline gap-2 mt-1">
                            <span className="text-3xl font-bold text-gray-900 tracking-tight" data-testid="total-revenue">
                                {data.currency} {formattedTotal}
                            </span>
                        </div>
                    </div>
                    {data.timezone && (
                        <span className="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-medium bg-gray-100 text-gray-700">
                            {data.timezone}
                        </span>
                    )}
                </div>

                <div className="grid grid-cols-2 gap-4 pt-4 border-t border-gray-100">
                    <div>
                        <p className="text-xs text-gray-500 font-medium uppercase tracking-wider">Property</p>
                        <p className="text-sm font-semibold text-gray-700 font-mono mt-1">
                            {data.property_id}{data.property_name ? ` — ${data.property_name}` : ''}
                        </p>
                    </div>
                    <div>
                        <p className="text-xs text-gray-500 font-medium uppercase tracking-wider">Reservations</p>
                        <p className="text-sm font-semibold text-gray-700 mt-1" data-testid="reservations-count">
                            {data.reservations_count} <span className="font-normal text-gray-400">bookings</span>
                        </p>
                    </div>
                </div>
            </div>
        </div>
    );
};
