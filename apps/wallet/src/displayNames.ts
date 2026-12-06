const TEST_MERCHANT_NAMES: Record<string, string> = {
  "geotech-demo": "GeoTech Tbilisi · Test Supplier",
  "tbilisitech-demo": "TbilisiTech Market · Test Supplier",
  "unverified-deals-demo": "FastDeals GE · Test Seller",
  "fakestore-tech-public": "Electronics Shop · Test Profile",
  "dummyjson-tech-public": "Device Market · Test Profile",
  "mtskheta-storage-test": "Mtskheta Storage · Test Supplier",
  "kutaisi-bytes-test": "Kutaisi Bytes · Test Supplier",
  "batumi-memory-test": "Batumi Memory · Test Supplier",
};

export function merchantDisplayName(id: string) {
  return TEST_MERCHANT_NAMES[id] ?? id;
}
