import React, { useEffect, useState } from "react";
import { RevenueSummary } from "./RevenueSummary";
import { SecureAPI } from "../lib/secureApi";
import { useAuth } from "../contexts/AuthContext.new";

interface TenantProperty {
  id: string;
  name: string;
  timezone: string;
}

const MONTH_OPTIONS = [
  { label: "All Time", value: "all" },
  { label: "March 2024", value: "2024-3" },
  { label: "February 2024", value: "2024-2" },
  { label: "April 2024", value: "2024-4" },
];

const Dashboard: React.FC = () => {
  const { user } = useAuth();
  const [properties, setProperties] = useState<TenantProperty[]>([]);
  const [selectedProperty, setSelectedProperty] = useState<string>("");
  const [selectedPeriod, setSelectedPeriod] = useState<string>("all");
  const [loadingProps, setLoadingProps] = useState<boolean>(true);
  const [propsError, setPropsError] = useState<string>("");

  useEffect(() => {
    let active = true;

    const loadProperties = async () => {
      setLoadingProps(true);
      setPropsError("");
      try {
        const list = await SecureAPI.getDashboardProperties();
        if (!active) return;
        const safeList = Array.isArray(list) ? list : [];
        setProperties(safeList);
        setSelectedProperty((prev) =>
          safeList.some((p) => p.id === prev) ? prev : safeList[0]?.id || ""
        );
      } catch (err) {
        if (!active) return;
        console.error("Failed to load tenant properties:", err);
        setPropsError("Failed to load your properties.");
        setProperties([]);
        setSelectedProperty("");
      } finally {
        if (active) setLoadingProps(false);
      }
    };

    loadProperties();
    return () => {
      active = false;
    };
  }, [user?.id, user?.tenant_id]);

  const parsedPeriod =
    selectedPeriod === "all"
      ? undefined
      : {
          year: Number(selectedPeriod.split("-")[0]),
          month: Number(selectedPeriod.split("-")[1]),
        };

  return (
    <div className="p-4 lg:p-6 min-h-full">
      <div className="max-w-7xl mx-auto">
        <h1 className="text-2xl font-bold mb-6 text-gray-900">Property Management Dashboard</h1>

        <div className="bg-white rounded-lg shadow-sm border border-gray-200 p-4 lg:p-6">
          <div className="mb-6">
            <div className="flex flex-col sm:flex-row sm:justify-between sm:items-start gap-4">
              <div>
                <h2 className="text-lg lg:text-xl font-medium text-gray-900 mb-2">Revenue Overview</h2>
                <p className="text-sm lg:text-base text-gray-600">
                  Monthly performance insights for your properties
                </p>
              </div>

              <div className="flex flex-col sm:flex-row gap-3">
                {/* Period Filter */}
                <div className="flex flex-col">
                  <label htmlFor="period-select" className="text-xs font-medium text-gray-700 mb-1">
                    Period
                  </label>
                  <div className="relative">
                    <select
                      id="period-select"
                      value={selectedPeriod}
                      onChange={(e) => setSelectedPeriod(e.target.value)}
                      className="appearance-none block w-full sm:w-44 pl-3 pr-9 py-2 bg-white text-gray-900 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 text-sm leading-5"
                    >
                      {MONTH_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    <svg
                      className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500"
                      viewBox="0 0 20 20"
                      fill="currentColor"
                      aria-hidden="true"
                    >
                      <path
                        fillRule="evenodd"
                        d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                        clipRule="evenodd"
                      />
                    </svg>
                  </div>
                </div>

                {/* Property Selector */}
                <div className="flex flex-col">
                  <label htmlFor="property-select" className="text-xs font-medium text-gray-700 mb-1">
                    Select Property
                  </label>
                  <div className="relative">
                    <select
                      id="property-select"
                      value={selectedProperty}
                      disabled={loadingProps || properties.length === 0}
                      onChange={(e) => setSelectedProperty(e.target.value)}
                      className="appearance-none block w-full sm:w-80 pl-3 pr-9 py-2 bg-white text-gray-900 border border-gray-300 rounded-md shadow-sm focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 text-sm leading-5 disabled:bg-gray-100"
                    >
                      {properties.map((property) => (
                        <option key={property.id} value={property.id}>
                          {property.name} ({property.timezone})
                        </option>
                      ))}
                    </select>
                    <svg
                      className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-500"
                      viewBox="0 0 20 20"
                      fill="currentColor"
                      aria-hidden="true"
                    >
                      <path
                        fillRule="evenodd"
                        d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z"
                        clipRule="evenodd"
                      />
                    </svg>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="space-y-6">
            {loadingProps ? (
              <div className="p-6 text-sm text-gray-500">Loading your properties...</div>
            ) : propsError ? (
              <div className="p-4 text-red-600 bg-red-50 rounded-lg text-sm">{propsError}</div>
            ) : !selectedProperty ? (
              <div className="p-6 text-sm text-gray-500">No properties found for your account.</div>
            ) : (
              <RevenueSummary
                key={`${user?.tenant_id || "anon"}-${selectedProperty}`}
                propertyId={selectedProperty}
                month={parsedPeriod?.month}
                year={parsedPeriod?.year}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Dashboard;
