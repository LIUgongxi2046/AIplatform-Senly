import type { ScreenProps } from "../../app/SenlyApplication";
import RunDetailPage from "./RunDetailPage";

export default function StatusCheckPage(props: ScreenProps) {
  return <RunDetailPage {...props} verifyStatus />;
}
