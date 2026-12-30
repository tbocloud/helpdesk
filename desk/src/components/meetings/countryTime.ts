import { createResource, dayjs } from "frappe-ui";
import { computed } from "vue";
import { TIME } from "./meetingBoard";

// a meeting's time in a country picked for it, and in each person's own
// (docs/meetings.md, "Country times"); what is sent and stored is the site's time

export interface CountryTime {
  /** a time zone, e.g. Asia/Dubai */
  value: string;
  /** "United Arab Emirates", "United States (New York)" */
  label: string;
}

export const countryTimes = createResource({
  url: "helpdesk.country_time.get_country_times",
  cache: ["CountryTimes"],
  onError() {},
});

export const countryOptions = computed<CountryTime[]>(
  () => countryTimes.data?.options ?? []
);

/** the reader's own time zone, as the list has it */
export const myZone = computed<string>(
  () => countryTimes.data?.mine || window.timezone?.user || dayjs.tz.guess()
);

const siteZone = () => window.timezone?.system || dayjs.tz.guess();

export function countryName(zone: string) {
  return countryOptions.value.find((c) => c.value === zone)?.label || zone;
}

/** a time read off the clock in `zone`, as the site's time */
export function toSite(wall: string, zone: string) {
  return dayjs.tz(wall, zone).tz(siteZone()).format("YYYY-MM-DD HH:mm:ss");
}

/** a site time, as the clock reads in `zone` */
export function inZone(siteTime: string, zone: string) {
  return dayjs.tz(siteTime, siteZone()).tz(zone);
}

/** whether both clocks read the same at a site time */
export function sameClock(siteTime: string, one: string, other: string) {
  return (
    inZone(siteTime, one).utcOffset() === inZone(siteTime, other).utcOffset()
  );
}

/** "1:30 PM – 2:00 PM", with the day when it isn't `day` there */
export function zoneRange(
  startsOn: string,
  endsOn: string,
  zone: string,
  day?: string
) {
  const start = inZone(startsOn, zone);
  const range = `${start.format(TIME)} – ${inZone(endsOn, zone).format(TIME)}`;
  return day && start.format("YYYY-MM-DD") !== day
    ? `${start.format("ddd D MMM")}, ${range}`
    : range;
}
