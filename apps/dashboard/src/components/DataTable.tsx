import { Table } from "@/components/ui/table";
import type { PropsWithChildren } from "react";

type DataTableProps = PropsWithChildren<{
  className?: string;
}>;

export default function DataTable({ children, className }: DataTableProps): JSX.Element {
  return (
    <div className={`overflow-x-auto border border-border ${className ?? ""}`}>
      <Table>
        {children}
      </Table>
    </div>
  );
}
