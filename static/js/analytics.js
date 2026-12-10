// Analytics charts: show a tooltip for the hovered day or month.
document.querySelectorAll("[data-chart]").forEach(function (chart) {
    var tooltip = chart.querySelector(".chart-tooltip");

    chart.querySelectorAll("[data-tip]").forEach(function (target) {
        target.addEventListener("pointerenter", function () {
            var box = target.getBoundingClientRect();
            var frame = chart.getBoundingClientRect();
            tooltip.textContent = target.dataset.tip;
            tooltip.style.left = box.left - frame.left + box.width / 2 + "px";
            var mark = target.querySelector(".hover-dot, .bar");
            var top = mark ? mark.getBoundingClientRect().top : box.bottom;
            tooltip.style.top = top - frame.top + "px";
            tooltip.hidden = false;
        });
    });

    chart.addEventListener("pointerleave", function () {
        tooltip.hidden = true;
    });
});
