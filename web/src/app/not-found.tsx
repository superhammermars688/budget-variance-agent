import { Button, Head, WRAP } from "@/components/ui";

export default function NotFound() {
  return (
    <>
      <Head title="This page does not exist" lead={<p>The address may be mistyped, or the page has moved.</p>} />
      <div className={`${WRAP} pb-24`}><Button href="/">Go to the overview</Button></div>
    </>
  );
}
