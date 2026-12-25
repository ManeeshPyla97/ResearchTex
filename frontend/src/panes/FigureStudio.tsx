import { useEffect, useMemo, useState } from "react";
import api from "../api";
import {
  dataFiles,
  filterPalettes,
  FONT_LABELS,
  FONT_NOTES,
  KIND_LABELS,
  NAME_RULE,
  PALETTE_NOTES,
  paletteGroups,
  paletteLabel,
  PRESET_LABELS,
  printedSize,
  SKETCH_FACE,
  SKETCH_INK,
  sketchDash,
  sketchSeries,
  startingChoices,
  tickLabel,
  ticks,
  type StudioChoices,
  type StudioColumns,
  type StudioOptions,
  type StudioPalette,
} from "../figure-studio";
import { keep, recall } from "../remember";
import { get, set, useStore } from "../store";
import { Button } from "../ui/Button";
import { ChipToggle, Empty, Field, Heading, Pressable, Segmented, Select, Switch } from "../ui/controls";
import { SearchIcon } from "../ui/icons";
import { Sheet } from "../ui/Sheet";

/** The Figure studio: a data file and a few choices become a figure.
 *
 *  Opened from a data file's menu in the Files drawer, from the Figures
 *  list's foot and from the palette. The form is on the left and a sketch
 *  of the figure on the right, drawn from the file's first rows at the
 *  width and in the colours and lettering the figure will print in, so a
 *  choice shows before anything runs. Make figure asks the server for the
 *  script, saves it into scripts/ through the ordinary file route, so it
 *  has a version in History, and runs it, which brings the script's pane
 *  forward with the real figure in it. The studio draws nothing itself.
 *
 *  The palettes are more than a segmented control holds, so they take the
 *  style guide's chooser: the chosen one shown as a block with Change, and
 *  Change turning the sheet's body into a list in place. */

const KEPT = "nexttex.figure-studio";

type Kept = Partial<Pick<StudioChoices, "kind" | "preset" | "width" | "palette" | "font" | "formats" | "dpi">>;

/** The remembered choices the server still offers; anything else is
 *  dropped so the default shows, rather than a choice the screen draws
 *  one way and the server refuses. */
function offered(kept: Kept, options: StudioOptions): Kept {
  const out: Kept = {};
  if (kept.kind && options.kinds.includes(kept.kind)) out.kind = kept.kind;
  if (kept.preset && kept.preset in options.presets) out.preset = kept.preset;
  if (kept.width && options.widths.includes(kept.width)) out.width = kept.width;
  if (kept.palette && options.palettes.some((one) => one.name === kept.palette)) out.palette = kept.palette;
  if (kept.font && options.fonts.includes(kept.font)) out.font = kept.font;
  if (kept.dpi && options.dpis.includes(kept.dpi)) out.dpi = kept.dpi;
  if (Array.isArray(kept.formats)) {
    const formats = kept.formats.filter((one) => options.formats.includes(one));
    if (formats.length) out.formats = formats;
  }
  return out;
}

export default function FigureStudio({ onMade }: { onMade: (path: string) => void }) {
  const projectId = useStore((s) => s.projectId);
  const tree = useStore((s) => s.tree);
  const opened = useStore((s) => s.studio);
  const files = useMemo(() => dataFiles(tree), [tree]);
  const [options, setOptions] = useState<StudioOptions | null>(null);
  const [data, setData] = useState(() => opened?.data || files[0] || "");
  const [columns, setColumns] = useState<StudioColumns | null>(null);
  const [choice, setChoice] = useState<StudioChoices | null>(null);
  const [problem, setProblem] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [making, setMaking] = useState(false);

  const close = () => set({ studio: null });

  useEffect(() => {
    if (!projectId) return;
    let live = true;
    api.studioOptions(projectId)
      .then((answer) => live && setOptions(answer))
      .catch((error: any) => live && setProblem(error?.message ?? String(error)));
    return () => {
      live = false;
    };
  }, [projectId]);

  // A data file chosen, or the first one once the tree has arrived.
  useEffect(() => {
    if (!data && files.length) setData(files[0]);
  }, [data, files]);

  useEffect(() => {
    if (!projectId || !data || !options) return;
    let live = true;
    setProblem("");
    // The last file's choices are not this one's: Make waits for these.
    setColumns(null);
    setChoice(null);
    api.studioColumns(projectId, data)
      .then((answer) => {
        if (!live) return;
        setColumns(answer);
        setChoice(startingChoices(data, answer, offered(recall<Kept>(KEPT, {}), options)));
      })
      .catch((error: any) => {
        if (!live) return;
        setColumns(null);
        setChoice(null);
        setProblem(error?.message ?? String(error));
      });
    return () => {
      live = false;
    };
  }, [projectId, data, options]);

  const change = (patch: Partial<StudioChoices>) => {
    setChoice((now) => {
      if (!now) return now;
      const next = { ...now, ...patch };
      const { kind, preset, width, palette, font, formats, dpi } = next;
      keep(KEPT, { kind, preset, width, palette, font, formats, dpi });
      return next;
    });
  };

  const palette = options?.palettes.find((one) => one.name === choice?.palette) ?? options?.palettes[0] ?? null;
  const scriptPath = choice ? `scripts/studio_${choice.name}.py` : "";
  const replaces = useMemo(() => {
    const walk = (node: typeof tree): boolean =>
      !!node && (node.path === scriptPath || (node.children ?? []).some(walk));
    return scriptPath ? walk(tree) : false;
  }, [tree, scriptPath]);
  const nameOk = !!choice && NAME_RULE.test(choice.name);
  const ready = !!choice && !!columns && choice.y.length > 0 && choice.formats.length > 0 && nameOk;

  const make = async () => {
    if (!projectId || !choice || !ready) return;
    setMaking(true);
    setProblem("");
    try {
      const answer = await api.studioScript(projectId, data, choice);
      await api.writeFile(projectId, answer.path, answer.text, false, "", true);
      set({ studio: null });
      onMade(answer.path);
    } catch (error: any) {
      setProblem(error?.message ?? String(error));
    } finally {
      if (get().studio) setMaking(false);
    }
  };

  return (
    <Sheet open onClose={close} label="Figure studio" testid="figure-studio" width={1040}>
      <Heading level={2} display>Figure studio</Heading>
      {choosing && options ? (
        <PaletteChooser
          palettes={options.palettes}
          chosen={choice?.palette ?? ""}
          onChoose={(name) => {
            change({ palette: name });
            setChoosing(false);
          }}
          onBack={() => setChoosing(false)}
        />
      ) : (
        <>
          <p className="t-meta mt-1 text-ink-2">
            Choose the data and how the figure should look. Make figure writes
            a script into scripts/ and runs it, so the figure, and the script
            that draws it, are yours to open and change.
          </p>
          {!files.length && tree ? (
            <Empty className="mt-4">
              This project has no .csv, .tsv or .txt file yet. Add one in the
              Files drawer, and it can be drawn here.
            </Empty>
          ) : (
            <div className="nx-studio">
              <div className="nx-studio-form" data-testid="studio-form">
                <p className="nx-sheet-label">Data</p>
                <Select
                  value={data}
                  aria-label="Data file"
                  data-testid="studio-data"
                  className="nx-studio-select"
                  onChange={(event) => setData(event.target.value)}
                >
                  {files.map((path) => (
                    <option key={path} value={path}>{path}</option>
                  ))}
                </Select>
                {choice && columns && options ? (
                  <>
                    <p className="nx-sheet-label">Plot as</p>
                    <Segmented
                      value={choice.kind}
                      label="Kind of plot"
                      testid="studio-kind"
                      onChange={(kind) => change({ kind })}
                      options={options.kinds.map((kind) => ({
                        value: kind, label: KIND_LABELS[kind] ?? kind, testid: `studio-kind-${kind}`,
                      }))}
                    />
                    <div className="nx-studio-pair">
                      <div>
                        <p className="nx-sheet-label">Across</p>
                        <Select
                          value={choice.x}
                          aria-label="Column across"
                          data-testid="studio-x"
                          className="nx-studio-select"
                          onChange={(event) => {
                            const x = event.target.value;
                            // A column across is not also a column up: its
                            // chip goes, so it could not be taken off.
                            const y = choice.y.filter((one) => one !== x);
                            const rest = columns.columns.find((one) => one !== x);
                            change({ x, y: y.length ? y : rest ? [rest] : [] });
                          }}
                        >
                          {columns.columns.map((name) => (
                            <option key={name} value={name}>{name}</option>
                          ))}
                        </Select>
                      </div>
                      <div>
                        <p className="nx-sheet-label">Label across</p>
                        <Field
                          value={choice.xlabel}
                          placeholder={choice.x}
                          aria-label="Label across"
                          data-testid="studio-xlabel"
                          maxLength={80}
                          onChange={(event) => change({ xlabel: event.target.value })}
                        />
                      </div>
                    </div>
                    <p className="nx-sheet-label">Up, as many as you like</p>
                    <div className="nx-studio-chips" data-testid="studio-y">
                      {columns.columns.filter((name) => name !== choice.x).map((name) => {
                        const on = choice.y.includes(name);
                        const index = choice.y.indexOf(name);
                        const colour = palette ? palette.colours[index % palette.colours.length] : undefined;
                        return (
                          <ChipToggle
                            key={name}
                            pressed={on}
                            data-testid="studio-y-column"
                            onChange={(pressed) =>
                              change({ y: pressed ? [...choice.y, name] : choice.y.filter((one) => one !== name) })
                            }
                          >
                            {on && colour ? <span className="nx-studio-dot" style={{ background: colour }} /> : null}
                            {name}
                          </ChipToggle>
                        );
                      })}
                    </div>
                    <p className="nx-sheet-label">Label up</p>
                    <Field
                      value={choice.ylabel}
                      placeholder={choice.y.length === 1 ? choice.y[0] : "None, the legend names them"}
                      aria-label="Label up"
                      data-testid="studio-ylabel"
                      maxLength={80}
                      onChange={(event) => change({ ylabel: event.target.value })}
                    />

                    <p className="nx-sheet-label">Colours</p>
                    {palette ? (
                      <div className="nx-template-chosen nx-studio-chosen" data-testid="studio-palette">
                        <Swatches colours={palette.colours} />
                        <div className="nx-template-text min-w-0">
                          <div className="t-ui text-ink">{paletteLabel(palette.name)}</div>
                          {PALETTE_NOTES[palette.name] ? (
                            <div className="t-meta text-ink-3">{PALETTE_NOTES[palette.name]}</div>
                          ) : null}
                        </div>
                        <Button variant="ghost" size="sm" data-testid="studio-palette-change" onClick={() => setChoosing(true)}>
                          Change
                        </Button>
                      </div>
                    ) : null}

                    <p className="nx-sheet-label">Lettering</p>
                    <Segmented
                      value={choice.font}
                      label="Lettering"
                      testid="studio-font"
                      onChange={(font) => change({ font })}
                      options={options.fonts.map((font) => ({
                        value: font, label: FONT_LABELS[font] ?? font, testid: `studio-font-${font}`,
                      }))}
                    />
                    <p className="t-meta mt-1 text-ink-3">{FONT_NOTES[choice.font] ?? ""}</p>

                    <div className="nx-studio-pair">
                      <div>
                        <p className="nx-sheet-label">Journal</p>
                        <Select
                          value={choice.preset}
                          aria-label="Journal"
                          data-testid="studio-preset"
                          className="nx-studio-select"
                          onChange={(event) => change({ preset: event.target.value })}
                        >
                          {Object.keys(options.presets).map((name) => (
                            <option key={name} value={name}>{PRESET_LABELS[name] ?? name}</option>
                          ))}
                        </Select>
                      </div>
                      <div>
                        <p className="nx-sheet-label">Width</p>
                        <Segmented
                          value={choice.width}
                          label="Width"
                          testid="studio-width"
                          onChange={(width) => change({ width })}
                          options={[
                            { value: "column", label: "One column", testid: "studio-width-column" },
                            { value: "page", label: "Whole page", testid: "studio-width-page" },
                          ]}
                        />
                      </div>
                    </div>

                    <p className="nx-sheet-label">Save as</p>
                    <div className="nx-studio-chips" data-testid="studio-formats">
                      {options.formats.map((format) => (
                        <ChipToggle
                          key={format}
                          pressed={choice.formats.includes(format)}
                          data-testid={`studio-format-${format}`}
                          onChange={(pressed) =>
                            change({
                              formats: pressed
                                ? options.formats.filter((one) => one === format || choice.formats.includes(one))
                                : choice.formats.filter((one) => one !== format),
                            })
                          }
                        >
                          {format.toUpperCase()}
                        </ChipToggle>
                      ))}
                    </div>
                    <p className="nx-sheet-label">Resolution, for PNG and TIFF</p>
                    <Segmented
                      value={String(choice.dpi)}
                      label="Resolution"
                      testid="studio-dpi"
                      onChange={(dpi) => change({ dpi: Number(dpi) })}
                      options={options.dpis.map((dpi) => ({
                        value: String(dpi), label: `${dpi} dpi`, testid: `studio-dpi-${dpi}`,
                      }))}
                    />

                    <div className="nx-studio-pair">
                      <div>
                        <p className="nx-sheet-label">Name</p>
                        <Field
                          value={choice.name}
                          aria-label="Figure name"
                          aria-invalid={!nameOk}
                          data-testid="studio-name"
                          className="nx-field-mono"
                          maxLength={40}
                          onChange={(event) => change({ name: event.target.value })}
                        />
                      </div>
                      <div className="nx-studio-switch">
                        <Switch
                          checked={choice.panel}
                          aria-label="Panel letter"
                          data-testid="studio-panel"
                          onChange={(panel) => change({ panel })}
                        />
                        <span className="t-ui text-ink-2">Panel letter a</span>
                      </div>
                    </div>
                    {!nameOk ? (
                      <p className="t-meta mt-1 text-error">
                        A name may use letters, digits, dashes and underscores.
                      </p>
                    ) : null}
                  </>
                ) : null}
              </div>
              <div className="nx-studio-side">
                {choice && columns && options && palette ? (
                  <Sketch options={options} columns={columns} choice={choice} palette={palette} />
                ) : (
                  <div className="nx-studio-waiting t-meta text-ink-3">
                    {problem ? "" : "Reading the data."}
                  </div>
                )}
              </div>
            </div>
          )}
          {problem ? (
            <p className="t-meta mt-3 text-error" role="alert" data-testid="studio-problem">{problem}</p>
          ) : null}
          <div className="nx-sheet-foot">
            {choice && replaces ? (
              <span className="t-meta mr-auto text-ink-3" data-testid="studio-replaces">
                This replaces {scriptPath}. History keeps the one before.
              </span>
            ) : null}
            <Button variant="quiet" size="md" onClick={close}>Cancel</Button>
            <Button variant="pen" size="md" data-testid="studio-make" disabled={!ready || making} onClick={make}>
              {making ? "Making the figure" : "Make figure"}
            </Button>
          </div>
        </>
      )}
    </Sheet>
  );
}

function Swatches({ colours, small = false }: { colours: string[]; small?: boolean }) {
  return (
    <span className={`nx-swatches${small ? " nx-swatches-sm" : ""}`} aria-hidden="true">
      {colours.map((colour, k) => (
        <span key={`${colour}-${k}`} className="nx-swatch" style={{ background: colour }} />
      ))}
    </span>
  );
}

function PaletteChooser({
  palettes,
  chosen,
  onChoose,
  onBack,
}: {
  palettes: StudioPalette[];
  chosen: string;
  onChoose: (name: string) => void;
  onBack: () => void;
}) {
  const [query, setQuery] = useState("");
  const groups = paletteGroups(filterPalettes(palettes, query));
  return (
    <div className="nx-template-browser" data-testid="studio-palettes">
      <Field
        autoFocus
        value={query}
        placeholder="Find a palette"
        aria-label="Find a palette"
        leading={<SearchIcon size={14} />}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          // Escape empties the field, then goes back; it never closes the
          // sheet under it.
          if (event.key !== "Escape") return;
          event.stopPropagation();
          event.preventDefault();
          if (query) setQuery("");
          else onBack();
        }}
      />
      <div className="nx-template-list">
        {groups.length ? (
          groups.map((group) => (
            <div key={group.heading}>
              <div className="nx-template-group t-meta">{group.heading}</div>
              {group.palettes.map((palette) => (
                <Pressable
                  key={palette.name}
                  className="nx-template-row nx-studio-palette-row"
                  aria-pressed={palette.name === chosen}
                  data-testid="studio-palette-row"
                  data-palette={palette.name}
                  onClick={() => onChoose(palette.name)}
                >
                  <Swatches colours={palette.colours} small />
                  <span className="min-w-0">
                    <span className="t-ui block text-ink">{paletteLabel(palette.name)}</span>
                    {PALETTE_NOTES[palette.name] ? (
                      <span className="t-meta block text-ink-3">{PALETTE_NOTES[palette.name]}</span>
                    ) : null}
                  </span>
                </Pressable>
              ))}
            </div>
          ))
        ) : (
          <Empty>No palette is called that.</Empty>
        )}
      </div>
      <div className="nx-sheet-foot">
        <Button variant="quiet" size="md" data-testid="studio-palettes-back" onClick={onBack}>Back</Button>
      </div>
    </div>
  );
}

/** The figure as it will print, drawn from the sample: its width and
 *  height in points as the viewBox, so the lettering is the size the
 *  script sets it at, on the paper, in the palette's colours. */
function Sketch({
  options,
  columns,
  choice,
  palette,
}: {
  options: StudioOptions;
  columns: StudioColumns;
  choice: StudioChoices;
  palette: StudioPalette;
}) {
  const size = printedSize(options, choice.preset, choice.width, choice.dpi);
  const [w, h] = [size.inches[0] * 72, size.inches[1] * 72];
  const face = SKETCH_FACE[choice.font] ?? SKETCH_FACE.paper;
  const { series, categories } = sketchSeries(columns, choice);
  const xs = series.flatMap((one) => one.points.map((p) => p[0]));
  const ys = series.flatMap((one) => one.points.map((p) => p[1]));
  const bar = choice.kind === "bar";
  const xt = bar ? [] : ticks(Math.min(...xs), Math.max(...xs), 5);
  const yt = ticks(bar ? Math.min(0, ...ys) : Math.min(...ys), Math.max(...ys), 5);
  const ylabel = choice.ylabel || (choice.y.length === 1 ? choice.y[0] : "");
  const xlabel = choice.xlabel || choice.x;
  // Room for the tick numbers and the labels, in points.
  const left = face.tick * 2.6 + (ylabel ? face.label * 1.5 : 0) + 4;
  const bottom = face.tick * 1.5 + face.label * 1.6 + (bar ? face.tick : 0);
  const top = choice.panel ? face.label * 1.4 : 6;
  const right = 8;
  const plotW = Math.max(w - left - right, 10);
  const plotH = Math.max(h - top - bottom, 10);
  const x0 = bar ? -0.6 : xt[0] ?? 0;
  const x1 = bar ? Math.max(categories.length - 0.4, 0.4) : xt[xt.length - 1] ?? 1;
  const y0 = yt[0] ?? 0;
  const y1 = yt[yt.length - 1] ?? 1;
  const sx = (x: number) => left + ((x - x0) / (x1 - x0 || 1)) * plotW;
  const sy = (y: number) => top + plotH - ((y - y0) / (y1 - y0 || 1)) * plotH;
  const colour = (k: number) => palette.colours[k % palette.colours.length];
  const slot = series.length ? 0.8 / series.length : 0.8;
  const step = Math.max(1, Math.ceil(categories.length / 8));

  return (
    <figure className="nx-studio-figure" data-testid="studio-sketch">
      <div className="nx-page nx-studio-paper">
        <svg
          viewBox={`0 0 ${w.toFixed(1)} ${h.toFixed(1)}`}
          role="img"
          aria-label={`Sketch of ${choice.name}: ${choice.y.join(", ")} against ${choice.x}`}
          style={{ fontFamily: face.family, display: "block", width: "100%", height: "auto" }}
        >
          <rect x="0" y="0" width={w} height={h} fill={SKETCH_INK.paper} />
          {series.length ? (
            <>
              {bar
                ? series.map((one, k) =>
                    one.points.map(([x, y]) => {
                      const left0 = sx(x - 0.4 + k * slot);
                      const right0 = sx(x - 0.4 + (k + 1) * slot);
                      const base = sy(Math.max(y0, 0));
                      return (
                        <rect
                          key={`${one.name}-${x}`}
                          x={left0}
                          width={Math.max(right0 - left0 - 0.4, 0.4)}
                          y={Math.min(sy(y), base)}
                          height={Math.abs(base - sy(y))}
                          fill={colour(k)}
                        />
                      );
                    }),
                  )
                : series.map((one, k) =>
                    choice.kind === "scatter" ? (
                      <g key={one.name} fill={colour(k)}>
                        {one.points.map(([x, y], n) => (
                          <circle key={n} cx={sx(x)} cy={sy(y)} r={1.75} />
                        ))}
                      </g>
                    ) : (
                      <polyline
                        key={one.name}
                        fill="none"
                        stroke={colour(k)}
                        strokeWidth={1.2}
                        strokeDasharray={sketchDash(k, palette.colours.length)}
                        strokeLinejoin="round"
                        points={one.points.map(([x, y]) => `${sx(x).toFixed(2)},${sy(y).toFixed(2)}`).join(" ")}
                      />
                    ),
                  )}
              {/* Two spines, ticks pointing in, as the style sheet draws them. */}
              <g stroke={SKETCH_INK.axis} strokeWidth={0.6} fill="none">
                <path d={`M${left} ${top} V${top + plotH} H${left + plotW}`} />
                {yt.map((value) => (
                  <path key={`y${value}`} d={`M${left} ${sy(value)} h3`} />
                ))}
                {xt.map((value) => (
                  <path key={`x${value}`} d={`M${sx(value)} ${top + plotH} v-3`} />
                ))}
              </g>
              <g fill={SKETCH_INK.text} fontSize={face.tick}>
                {yt.map((value) => (
                  <text key={`yl${value}`} x={left - 3} y={sy(value)} textAnchor="end" dominantBaseline="middle">
                    {tickLabel(value)}
                  </text>
                ))}
                {xt.map((value) => (
                  <text key={`xl${value}`} x={sx(value)} y={top + plotH + face.tick + 2} textAnchor="middle">
                    {tickLabel(value)}
                  </text>
                ))}
                {categories.map((name, k) =>
                  k % step === 0 ? (
                    <text
                      key={`c${k}`}
                      x={sx(k)}
                      y={top + plotH + face.tick + 2}
                      textAnchor="end"
                      transform={`rotate(-45 ${sx(k)} ${top + plotH + face.tick + 2})`}
                    >
                      {name.slice(0, 12)}
                    </text>
                  ) : null,
                )}
              </g>
              <g fill={SKETCH_INK.text} fontSize={face.label} fontWeight={face.labelWeight}>
                <text x={left + plotW / 2} y={h - face.label * 0.4} textAnchor="middle">{xlabel}</text>
                {ylabel ? (
                  <text
                    x={face.label}
                    y={top + plotH / 2}
                    textAnchor="middle"
                    transform={`rotate(-90 ${face.label} ${top + plotH / 2})`}
                  >
                    {ylabel}
                  </text>
                ) : null}
                {choice.panel ? (
                  <text x={left - face.tick * 2} y={face.label} fontWeight={700}>a</text>
                ) : null}
              </g>
              {series.length > 1 ? (
                <g fontSize={face.tick} fill={SKETCH_INK.text}>
                  {series.map((one, k) => (
                    <g key={one.name} transform={`translate(${left + plotW - 4} ${top + 6 + k * face.tick * 1.3})`}>
                      {choice.kind === "scatter" ? (
                        <circle cx={-9} cy={0} r={1.75} fill={colour(k)} />
                      ) : bar ? (
                        <rect x={-13} y={-3} width={8} height={6} fill={colour(k)} />
                      ) : (
                        <path d="M-14 0 h10" stroke={colour(k)} strokeWidth={1.2} strokeDasharray={sketchDash(k, palette.colours.length)} />
                      )}
                      <text x={-18} y={0} textAnchor="end" dominantBaseline="middle">{one.name}</text>
                    </g>
                  ))}
                </g>
              ) : null}
            </>
          ) : (
            <text x={w / 2} y={h / 2} textAnchor="middle" fontSize={10} fill={SKETCH_INK.text}>
              No numbers to draw in these columns.
            </text>
          )}
        </svg>
      </div>
      <figcaption className="t-meta mt-2 text-ink-2">
        <span className="tnum" data-testid="studio-size">
          {size.inches[0].toFixed(2)} by {size.inches[1].toFixed(2)} in, {size.pixels[0]} by {size.pixels[1]} px at {choice.dpi} dpi
        </span>
        <span className="block text-ink-3">
          A sketch from the first {columns.sample.length} rows. Make figure draws the real one.
        </span>
      </figcaption>
    </figure>
  );
}
