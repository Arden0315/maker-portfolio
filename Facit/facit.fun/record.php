<?php
// Allow only POST requests for score submission
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    // Allow only POST requests
    if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
        http_response_code(405);
        echo json_encode(['error' => 'Method not allowed']);
        exit;
    }

    // Get the raw POST data
    $data = json_decode(file_get_contents('php://input'), true);

    if (!isset($data['name']) || !isset($data['score']) || !isset($data['numQuestions'])) {
        http_response_code(400);
        echo json_encode(['error' => 'Invalid input']);
        exit;
    }

    $name = strtolower($data['name']); // Normalize name to lowercase
    $score = intval($data['score']);
    $numQuestions = intval($data['numQuestions']);
    $ipAddress = $_SERVER['REMOTE_ADDR'];
    $timestamp = date('Y-m-d H:i:s');

    // Read the existing records
    $filename = '../../record/record.json'; // Update the path to record.json
    if (file_exists($filename)) {
        $records = json_decode(file_get_contents($filename), true);
    } else {
        $records = [];
    }

    // Update or add the score
    if (isset($records[$name])) {
        $records[$name] += $score;
    } else {
        $records[$name] = $score;
    }

    // Save the updated records
    file_put_contents($filename, json_encode($records, JSON_PRETTY_PRINT));

    // Log the transaction
    $transactionFilename = '../../record/transaction.json';
    $transaction = [
        'name' => $name,
        'score' => $score,
        'num_questions' => $numQuestions,
        'ip_address' => $ipAddress,
        'timestamp' => $timestamp
    ];
    if (file_exists($transactionFilename)) {
        $transactions = json_decode(file_get_contents($transactionFilename), true);
    } else {
        $transactions = [];
    }
    $transactions[] = $transaction;
    file_put_contents($transactionFilename, json_encode($transactions, JSON_PRETTY_PRINT));

    // Return a success response
    echo json_encode(['success' => true]);
    exit;
}

// Allow GET requests for fetching records
if ($_SERVER['REQUEST_METHOD'] === 'GET') {
    $filename = '../../record/record.json'; // Update the path to record.json
    if (file_exists($filename)) {
        $records = json_decode(file_get_contents($filename), true);
        echo json_encode($records);
    } else {
        http_response_code(404);
        echo json_encode(['error' => 'Records not found']);
    }
    exit;
}

// Method not allowed
http_response_code(405);
echo json_encode(['error' => 'Method not allowed']);
?>
