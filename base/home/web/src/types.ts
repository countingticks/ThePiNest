export type Service = {
  id: string;
  name: string;
  description: string | null;
  url: string | null;
  address: string | null;
  status: "up" | "down";
};

export type ServicesResponse = { services: Service[] };
