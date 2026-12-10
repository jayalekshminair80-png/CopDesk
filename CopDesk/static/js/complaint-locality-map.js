(() => {
    const mapContainer = document.querySelector('.pc-locality-map');
    const localityInput = document.getElementById('id_locality');
    const districtSelect = document.getElementById('kerala-district-select');
    const mapSvg = document.querySelector('.pc-district-map-svg');
    const mapLoading = document.querySelector('.pc-map-loading');
    const mapStatus = document.getElementById('kerala-map-status');

    if (!mapContainer || !localityInput || !districtSelect || !mapSvg || !mapLoading || !mapStatus) {
        return;
    }

    const svgNamespace = 'http://www.w3.org/2000/svg';
    const width = 480;
    const height = 640;
    const padding = 22;
    let districts = [];
    let districtPaths = new Map();

    function getRings(geometry) {
        if (geometry.type === 'Polygon') {
            return [geometry.coordinates];
        }
        if (geometry.type === 'MultiPolygon') {
            return geometry.coordinates;
        }
        throw new Error(`Unsupported district geometry: ${geometry.type}`);
    }

    function createSvgElement(tagName, attributes) {
        const element = document.createElementNS(svgNamespace, tagName);
        Object.entries(attributes).forEach(([name, value]) => {
            element.setAttribute(name, value);
        });
        return element;
    }

    function allPositions(feature) {
        return getRings(feature.geometry)
            .flatMap((polygon) => polygon)
            .flatMap((ring) => ring);
    }

    function createPathData(feature, project) {
        return getRings(feature.geometry)
            .map((polygon) => polygon.map((ring) => {
                const points = ring.map(project);
                return `M ${points.map(([x, y]) => `${x.toFixed(2)} ${y.toFixed(2)}`).join(' L ')} Z`;
            }).join(' '))
            .join(' ');
    }

    function setSelectedDistrict(name, updateInput) {
        districtSelect.value = name;
        districtPaths.forEach((path, districtName) => {
            const selected = districtName === name;
            path.classList.toggle('is-selected', selected);
            path.setAttribute('aria-pressed', String(selected));
        });
        if (updateInput) {
            localityInput.value = name;
            localityInput.dispatchEvent(new Event('input', { bubbles: true }));
            localityInput.dispatchEvent(new Event('change', { bubbles: true }));
        }
        mapStatus.textContent = `Selected district: ${name}. This will be saved as the complaint locality.`;
    }

    function renderDistricts(collection) {
        districts = collection.features
            .filter((feature) => feature.properties && feature.properties.district)
            .sort((first, second) => first.properties.district.localeCompare(second.properties.district));

        if (districts.length !== 14) {
            throw new Error(`Expected 14 Kerala districts, received ${districts.length}.`);
        }

        districtSelect.replaceChildren(new Option('Choose a district…', ''));
        const positions = districts.flatMap(allPositions);
        const latitudes = positions.map((position) => position[1]);
        const meanLatitude = (Math.min(...latitudes) + Math.max(...latitudes)) / 2;
        const longitudeScale = Math.cos(meanLatitude * Math.PI / 180);
        const projectedPositions = positions.map(([longitude, latitude]) => [
            longitude * longitudeScale,
            latitude,
        ]);
        const minX = Math.min(...projectedPositions.map(([x]) => x));
        const maxX = Math.max(...projectedPositions.map(([x]) => x));
        const minY = Math.min(...projectedPositions.map(([, y]) => y));
        const maxY = Math.max(...projectedPositions.map(([, y]) => y));
        const scale = Math.min(
            (width - padding * 2) / (maxX - minX),
            (height - padding * 2) / (maxY - minY),
        );
        const drawnWidth = (maxX - minX) * scale;
        const drawnHeight = (maxY - minY) * scale;
        const offsetX = (width - drawnWidth) / 2;
        const offsetY = (height - drawnHeight) / 2;
        const project = ([longitude, latitude]) => [
            offsetX + (longitude * longitudeScale - minX) * scale,
            height - offsetY - (latitude - minY) * scale,
        ];

        districts.forEach((feature) => {
            const name = feature.properties.district;
            const path = createSvgElement('path', {
                d: createPathData(feature, project),
                class: 'pc-district-shape',
                role: 'button',
                tabindex: '0',
                'aria-label': `Select ${name} district`,
                'aria-pressed': 'false',
                'data-district': name,
                'fill-rule': 'evenodd',
            });
            const title = createSvgElement('title', {});
            title.textContent = name;
            path.appendChild(title);
            path.addEventListener('click', () => setSelectedDistrict(name, true));
            path.addEventListener('keydown', (event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    setSelectedDistrict(name, true);
                }
            });
            mapSvg.appendChild(path);
            districtPaths.set(name, path);

            const option = document.createElement('option');
            option.value = name;
            option.textContent = name;
            districtSelect.appendChild(option);
        });

        mapLoading.hidden = true;
        mapSvg.removeAttribute('hidden');
        const initialDistrict = districts.find(
            (feature) => feature.properties.district.toLocaleLowerCase() === localityInput.value.trim().toLocaleLowerCase(),
        );
        if (initialDistrict) {
            setSelectedDistrict(initialDistrict.properties.district, false);
        } else {
            mapStatus.textContent = 'Choose a Kerala district from the map or list, or enter another locality above.';
        }
    }

    districtSelect.addEventListener('change', () => {
        if (districtSelect.value) {
            setSelectedDistrict(districtSelect.value, true);
        }
    });

    localityInput.addEventListener('input', () => {
        const typedValue = localityInput.value.trim();
        const match = districts.find(
            (feature) => feature.properties.district.toLocaleLowerCase() === typedValue.toLocaleLowerCase(),
        );
        if (match) {
            setSelectedDistrict(match.properties.district, false);
        } else {
            districtSelect.value = '';
            districtPaths.forEach((path) => {
                path.classList.remove('is-selected');
                path.setAttribute('aria-pressed', 'false');
            });
            mapStatus.textContent = typedValue
                ? `“${typedValue}” remains as the locality entered in the form.`
                : 'Choose a Kerala district from the map or list, or enter another locality above.';
        }
    });

    fetch(mapContainer.dataset.geojsonUrl, { credentials: 'same-origin' })
        .then((response) => {
            if (!response.ok) {
                throw new Error(`District map request failed with status ${response.status}.`);
            }
            return response.json();
        })
        .then(renderDistricts)
        .catch((error) => {
            console.error('Unable to load Kerala district boundaries.', error);
            mapLoading.textContent = 'The district map could not be loaded. You can still enter a locality above.';
            mapStatus.textContent = 'District options are unavailable. Enter the locality manually or try again later.';
            districtSelect.replaceChildren(new Option('District map unavailable', ''));
            districtSelect.disabled = true;
        });
})();
