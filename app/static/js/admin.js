document.addEventListener("DOMContentLoaded", function () {
    const searchInputs = document.querySelectorAll(".js-table-search");

    searchInputs.forEach(function (input) {
        input.addEventListener("input", function () {
            const query = input.value.trim().toLocaleLowerCase("id");
            const table = input.closest(".content-card")
                ?.querySelector(".admin-table");

            if (!table) return;

            const rows = table.querySelectorAll("tbody tr.js-data-row");
            const noResults = table.querySelector(".js-no-results");
            let visibleCount = 0;

            rows.forEach(function (row) {
                const text = row.textContent.toLocaleLowerCase("id");
                const visible = text.includes(query);

                row.classList.toggle("d-none", !visible);

                if (visible) visibleCount++;
            });

            if (noResults) {
                noResults.classList.toggle(
                    "d-none",
                    visibleCount !== 0 || rows.length === 0
                );
            }
        });
    });
});
