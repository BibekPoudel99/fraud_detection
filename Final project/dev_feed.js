
/* =========================================
   FRAUDGUARD AI - DEVELOPMENT FEED
   ========================================= */

export function startDevFeed(onPrediction) {

    const tiers = ["LOW", "REVIEW", "HIGH_RISK"];

    const sources = [
        "Mobile Banking",
        "Web Banking",
        "ATM",
        "QR Payment",
        "Card Payment"
    ];

    let transactionNumber = 1001;

    function generatePrediction() {

        const tier =
            tiers[Math.floor(Math.random() * tiers.length)];

        const prediction = {
            prediction_id: `PRED-${transactionNumber}`,

            transaction_id: `TXN-${transactionNumber}`,

            account_id:
                `ACC-${Math.floor(10000 + Math.random() * 90000)}`,

            model_score: Number(
                (Math.random() * 100).toFixed(2)
            ),

            tier: tier,

            source:
                sources[Math.floor(Math.random() * sources.length)],

            created_at: new Date().toISOString()
        };

        onPrediction(prediction);

        transactionNumber++;
    }

    // Initial demo predictions
    for (let i = 0; i < 5; i++) {
        generatePrediction();
    }

    // Generate new prediction every 3 seconds
    const intervalId = window.setInterval(
        generatePrediction,
        3000
    );

    // Return stop function
    return function stopDevFeed() {
        window.clearInterval(intervalId);
    };
}
