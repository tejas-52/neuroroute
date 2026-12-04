import { Empty } from "../../components/ui";
import { useMe } from "../kit";
import { EmployeeDetail } from "./Employees";

export default function Profile() {
  const { me } = useMe();
  if (!me.employee) return <Empty>This account isn't linked to an employee record, so there is no profile to show.</Empty>;
  return <EmployeeDetail id={me.employee.id} self />;
}
