// CDLOD terrain: one shared grid mesh, displaced and geomorphed per node.
// Heights come from RG8 textures holding little-endian uint16 samples.
shader_type spatial;
render_mode cull_back;

// Position the LOD is computed from (the player camera, also during shadow passes).
global uniform vec3 terrain_lod_camera;

uniform sampler2D heightmap : filter_nearest, repeat_disable;
uniform ivec2 texel_offset;      // node's first texel inside its tile
uniform vec2 node_origin;        // world XZ of the node's south-west corner
uniform float spacing = 1.0;     // metres per texel at this level
uniform vec2 morph_range = vec2(100.0, 200.0);  // start, end distance in metres
uniform float height_offset = 200.0;
uniform float height_step = 0.02;
uniform int tile_quads = 512;
uniform int debug_level = -1;    // >= 0: tint by LOD level (F4 in the game)

varying vec3 v_world;
varying float v_snow;        // 1 = snow surface, 0 = rock (used by light())
varying vec3 v_glint;        // view-space normal of the snow crystal facet
varying float v_glint_amount;

// Snow look, tunable from the material or the editor.
uniform vec3 snow_albedo : source_color = vec3(0.86, 0.88, 0.92);
uniform vec3 rock_albedo : source_color = vec3(0.30, 0.29, 0.28);
uniform float rock_slope_start = 0.20;   // 1 - normal.y, ~37 degrees
uniform float rock_slope_end = 0.32;     // ~47 degrees
uniform float scoured_height = 880.0;    // wind-blown summits show patchy rock above this
uniform vec2 wind_dir = vec2(0.8, -0.6); // prevailing wind (world XZ), shapes ripples
uniform float glitter_density = 90.0;    // crystal facets per metre
uniform float glitter_strength = 6.0;
uniform float glitter_distance = 25.0;   // glitter fades out by this distance (m)

float height_texel(ivec2 t) {
	t = clamp(t, ivec2(0), ivec2(tile_quads));
	vec2 rg = round(texelFetch(heightmap, t, 0).rg * 255.0);
	return height_offset + (rg.r + rg.g * 256.0) * height_step;
}

float height_at(vec2 g) {
	vec2 t = vec2(texel_offset) + g;
	ivec2 i = ivec2(floor(t));
	vec2 f = t - vec2(i);
	float h00 = height_texel(i);
	float h10 = height_texel(i + ivec2(1, 0));
	float h01 = height_texel(i + ivec2(0, 1));
	float h11 = height_texel(i + ivec2(1, 1));
	return mix(mix(h00, h10, f.x), mix(h01, h11, f.x), f.y);
}

vec2 to_world(vec2 g) {
	// Grid +x = east = world +X; grid +y = north = world -Z.
	return node_origin + vec2(g.x, -g.y) * spacing;
}

void vertex() {
	vec2 g = VERTEX.xz;
	vec2 w = to_world(g);
	float h = height_at(g);
	float d = distance(terrain_lod_camera, vec3(w.x, h, w.y));
	float morph = clamp((d - morph_range.x) / (morph_range.y - morph_range.x), 0.0, 1.0);
	// Collapse odd vertices onto their even neighbour as the coarser level takes over.
	vec2 gm = g - fract(g * 0.5) * 2.0 * morph;
	w = to_world(gm);
	h = height_at(gm);

	float hw = height_at(gm - vec2(1.0, 0.0));
	float he = height_at(gm + vec2(1.0, 0.0));
	float hs = height_at(gm - vec2(0.0, 1.0));
	float hn = height_at(gm + vec2(0.0, 1.0));
	float dhdx = (he - hw) / (2.0 * spacing);
	float dhdz = -(hn - hs) / (2.0 * spacing);
	NORMAL = normalize(vec3(-dhdx, 1.0, -dhdz));
	VERTEX = vec3(w.x, h, w.y);
	v_world = VERTEX;
}

// ---- Procedural noise (no texture assets needed) ----

float hash12(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

vec3 hash33(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.xxy + p.yxx) * p.zyx);
}

// Value noise with analytic derivatives: (value, d/dx, d/dy).
vec3 noised(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	vec2 du = 6.0 * f * (1.0 - f);
	float a = hash12(i);
	float b = hash12(i + vec2(1.0, 0.0));
	float c = hash12(i + vec2(0.0, 1.0));
	float d = hash12(i + vec2(1.0, 1.0));
	float k = a - b - c + d;
	return vec3(a + (b - a) * u.x + (c - a) * u.y + k * u.x * u.y,
		du * vec2(b - a + k * u.y, c - a + k * u.x));
}

// Height-field gradient (d/dx, d/dz in metres) of layered snow relief.
vec2 snow_relief(vec2 xz, float detail) {
	vec2 w = normalize(wind_dir);
	mat2 to_wind = mat2(vec2(w.x, -w.y), vec2(w.y, w.x));
	vec2 g = vec2(0.0);
	// Wind ripples: stretched across the wind, ~1.5 m apart, 3 cm high.
	vec2 q = to_wind * xz;
	vec3 r = noised(q * vec2(0.7, 0.12));
	g += (transpose(to_wind) * (r.yz * vec2(0.7, 0.12))) * 0.03;
	// Drifts and dunes, ~12 m.
	vec3 m = noised(xz / 12.0);
	g += m.yz / 12.0 * 0.35;
	// Fine crust, ~35 cm, only up close.
	if (detail > 0.0) {
		vec3 f1 = noised(xz / 0.35);
		vec3 f2 = noised(xz / 0.11 + 17.0);
		g += (f1.yz / 0.35 * 0.006 + f2.yz / 0.11 * 0.0015) * detail;
	}
	return g;
}

void fragment() {
	vec3 geo_n = normalize((INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz);
	float dist = length(v_world - CAMERA_POSITION_WORLD);
	float near_detail = 1.0 - smoothstep(25.0, 70.0, dist);

	// Where snow cannot stay: steep faces and wind-scoured summits.
	float slope = 1.0 - geo_n.y;
	float blotch = noised(v_world.xz / 18.0).x;
	float rock = smoothstep(rock_slope_start, rock_slope_end, slope + (blotch - 0.5) * 0.08);
	float scour = smoothstep(scoured_height, scoured_height + 60.0, v_world.y);
	rock = max(rock, scour * smoothstep(0.62, 0.8, blotch + slope * 2.0));
	v_snow = 1.0 - rock;

	// Snow surface normal.
	vec2 grad = snow_relief(v_world.xz, near_detail);
	vec3 snow_n = normalize(geo_n - vec3(grad.x, 0.0, grad.y) * geo_n.y);

	// Rock: triplanar-ish blotches with strong bumps.
	vec3 rb = noised(v_world.xz / 1.7) * 0.6 + noised(vec2(v_world.x + v_world.z, v_world.y) / 0.6) * 0.4;
	vec3 rock_n = normalize(geo_n - vec3(rb.y, 0.0, rb.z) * 0.6);
	vec3 rock_col = rock_albedo * (0.75 + 0.5 * rb.x);

	// Large-scale variation keeps big fields from looking flat.
	float macro = noised(v_world.xz / 90.0).x * 0.6 + noised(v_world.xz / 23.0).x * 0.4;
	vec3 snow_col = snow_albedo * mix(0.93, 1.0, macro);

	vec3 n = normalize(mix(rock_n, snow_n, v_snow));
	ALBEDO = mix(rock_col, snow_col, v_snow);
	ROUGHNESS = mix(0.9, 0.65, v_snow);
	SPECULAR = mix(0.3, 0.45, v_snow);
	NORMAL = normalize((VIEW_MATRIX * vec4(n, 0.0)).xyz);

	// Glitter: each crystal cell gets a random facet normal around the surface normal.
	vec3 cell = floor(v_world * glitter_density);
	vec3 rnd = hash33(cell);
	vec3 facet = normalize(n * 1.5 + (rnd - 0.5) * 2.0);
	v_glint = normalize((VIEW_MATRIX * vec4(facet, 0.0)).xyz);
	v_glint_amount = step(0.9, hash12(cell.xz + cell.y)) * (1.0 - smoothstep(glitter_distance * 0.5, glitter_distance, dist)) * v_snow;

	if (debug_level >= 0) {
		vec3 tints[7] = vec3[](vec3(1, 0.3, 0.3), vec3(1, 0.7, 0.2), vec3(1, 1, 0.3),
			vec3(0.4, 1, 0.4), vec3(0.3, 0.8, 1), vec3(0.5, 0.4, 1), vec3(1, 0.4, 1));
		ALBEDO *= tints[debug_level % 7];
	}
}

void light() {
	float ndl = dot(NORMAL, LIGHT);
	// Snow scatters light below its surface: soft wrap-around diffuse.
	float wrap = mix(0.0, 0.3, v_snow);
	float diffuse = max((ndl + wrap) / (1.0 + wrap), 0.0);
	DIFFUSE_LIGHT += diffuse * ATTENUATION * LIGHT_COLOR / PI;

	// Broad sheen (GGX-like lobe), stronger at grazing angles on snow.
	vec3 h = normalize(LIGHT + VIEW);
	float ndh = max(dot(NORMAL, h), 0.0);
	float a2 = pow(ROUGHNESS, 4.0);
	float denom = ndh * ndh * (a2 - 1.0) + 1.0;
	float ggx = a2 / (PI * denom * denom);
	float fresnel = 0.04 + 0.96 * pow(1.0 - max(dot(VIEW, h), 0.0), 5.0);
	SPECULAR_LIGHT += ggx * fresnel * max(ndl, 0.0) * ATTENUATION * LIGHT_COLOR * SPECULAR_AMOUNT * 0.25;

	// Sparkle from individual crystal facets facing the sun.
	float spark = pow(max(dot(v_glint, h), 0.0), 900.0) * v_glint_amount;
	SPECULAR_LIGHT += spark * glitter_strength * step(0.0, ndl) * ATTENUATION * LIGHT_COLOR;
}
